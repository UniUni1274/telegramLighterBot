"""Telegram bot integration for the Lighter RSI strategy."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.error import BadRequest
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CallbackContext,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
)

from .config import Config, load_config
from .lighter_client import LighterAPIError, LighterClient
from .models import PercentageOptions, RsiSignal, TradeResult
from .notification_manager import SessionStore
from .rsi_monitor import RsiMonitor
from .storage import SubscriptionStore
from .trade_manager import TradeManager
from .trade_monitor import TradeMonitor


@dataclass(slots=True)
class BotState:
    config: Config
    client: LighterClient
    rsi_monitor: RsiMonitor
    trade_manager: TradeManager
    sessions: SessionStore
    subscriptions: set[int]
    subscription_store: SubscriptionStore
    trade_monitor: TradeMonitor
    default_percentages: dict[int, int]


class TelegramLighterBot:
    """High level orchestrator for the Telegram bot."""

    def __init__(self, config: Config, *, data_dir: Path | None = None) -> None:
        data_dir = data_dir or Path("data")
        subscription_store = SubscriptionStore(data_dir / "subscribers.json")
        subscriptions = subscription_store.load()

        client = LighterClient(config.lighter_base_url, config.lighter_api_key)
        rsi_monitor = RsiMonitor(client, config.enabled_symbols)
        trade_manager = TradeManager(client, config.leverage)
        sessions = SessionStore()

        trade_monitor = TradeMonitor(client, self._handle_trade_closed)

        self.state = BotState(
            config=config,
            client=client,
            rsi_monitor=rsi_monitor,
            trade_manager=trade_manager,
            sessions=sessions,
            subscriptions=subscriptions,
            subscription_store=subscription_store,
            trade_monitor=trade_monitor,
            default_percentages={},
        )
        self._application: Application | None = None

    async def run(self) -> None:
        """Start polling updates and background jobs."""

        application = (
            ApplicationBuilder()
            .token(self.state.config.telegram_token)
            .post_stop(self._on_application_stop)
            .build()
        )
        self._application = application

        application.add_handler(CommandHandler("start", self.cmd_start))
        application.add_handler(CommandHandler("help", self.cmd_help))
        application.add_handler(CommandHandler("subscribe", self.cmd_subscribe))
        application.add_handler(CommandHandler("unsubscribe", self.cmd_unsubscribe))
        application.add_handler(CommandHandler("tokens", self.cmd_tokens))
        application.add_handler(CommandHandler("account", self.cmd_account))
        application.add_handler(CommandHandler("status", self.cmd_status))
        application.add_handler(CommandHandler("setdefault", self.cmd_setdefault))
        application.add_handler(CommandHandler("rsi", self.cmd_rsi))
        application.add_handler(CallbackQueryHandler(self.on_callback))

        job_queue = application.job_queue
        job_queue.run_repeating(self._poll_rsi_job, interval=self.state.config.poll_interval_seconds, first=5)
        job_queue.run_repeating(self._poll_trades_job, interval=60, first=60)

        await application.initialize()
        await application.start()
        await application.updater.start_polling()
        await application.updater.idle()

    async def _on_application_stop(self, application: Application) -> None:  # pragma: no cover - cleanup
        await self.state.client.close()

    # ------------------------------------------------------------------
    # Command handlers
    # ------------------------------------------------------------------

    async def cmd_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not update.effective_chat:
            return
        chat_id = update.effective_chat.id
        self.state.subscriptions.add(chat_id)
        self.state.subscription_store.save(self.state.subscriptions)
        await update.message.reply_text(
            "📈 Welcome to the Lighter RSI bot!\n"
            "You will now receive RSI crossover alerts for: "
            f"{', '.join(self.state.config.enabled_symbols)}.\n"
            "Use /help to see available commands."
        )

    async def cmd_help(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not update.message:
            return
        await update.message.reply_text(
            "Available commands:\n"
            "• /subscribe – Receive RSI alerts.\n"
            "• /unsubscribe – Stop receiving alerts.\n"
            "• /tokens – List monitored tokens.\n"
            "• /account – Show current balance snapshot.\n"
            "• /status – Show active signals and trades.\n"
            "• /setdefault <percentage> – Remember a preferred allocation.\n"
            "• /rsi <token?> – Fetch on-demand RSI values."
        )

    async def cmd_subscribe(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not update.effective_chat:
            return
        chat_id = update.effective_chat.id
        if chat_id in self.state.subscriptions:
            await update.message.reply_text("You are already subscribed.")
            return
        self.state.subscriptions.add(chat_id)
        self.state.subscription_store.save(self.state.subscriptions)
        await update.message.reply_text("Subscribed! RSI alerts will be delivered here.")

    async def cmd_unsubscribe(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not update.effective_chat:
            return
        chat_id = update.effective_chat.id
        if chat_id not in self.state.subscriptions:
            await update.message.reply_text("You are not subscribed.")
            return
        self.state.subscriptions.discard(chat_id)
        self.state.subscription_store.save(self.state.subscriptions)
        await update.message.reply_text("Unsubscribed. You can rejoin anytime with /subscribe.")

    async def cmd_tokens(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not update.message:
            return
        symbols = ", ".join(self.state.config.enabled_symbols)
        await update.message.reply_text(f"Tracking tokens: {symbols}")

    async def cmd_account(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not update.message:
            return
        try:
            account = await self.state.client.fetch_account()
        except LighterAPIError as exc:
            await update.message.reply_text(f"Failed to fetch account: {exc}")
            return
        await update.message.reply_text(
            "💰 Account snapshot:\n"
            f"Balance: ${account.balance:,.2f}\n"
            f"Available: ${account.available_margin:,.2f}\n"
            f"Updated: {account.timestamp.strftime('%Y-%m-%d %H:%M:%S UTC')}"
        )

    async def cmd_status(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not update.message:
            return
        active_sessions = [session for session in self.state.sessions.all() if session.is_active()]
        if not active_sessions:
            await update.message.reply_text("No active signals right now.")
            return
        lines = ["Active signals:"]
        for session in active_sessions:
            default_text = (
                f"Selection: {session.percentage}% (${session.amount_usd:,.2f})"
                if session.percentage
                else "Awaiting selection"
            )
            lines.append(
                f"• {session.signal.symbol} {session.signal.cross.label} ({session.signal.timeframe})"
                f" – expires {session.expires_at.strftime('%H:%M UTC')} – {default_text}"
            )
        await update.message.reply_text("\n".join(lines))

    async def cmd_setdefault(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not update.message or not update.effective_chat:
            return
        chat_id = update.effective_chat.id
        if not context.args:
            current = self.state.default_percentages.get(chat_id)
            if current:
                await update.message.reply_text(f"Current default allocation: {current}% of available margin.")
            else:
                await update.message.reply_text("No default allocation set. Provide a percentage between 5 and 100.")
            return
        try:
            value = int(context.args[0])
        except ValueError:
            await update.message.reply_text("Please provide a numeric percentage, e.g. /setdefault 25")
            return
        if value <= 0 or value > 100:
            await update.message.reply_text("Percentage must be between 1 and 100.")
            return
        self.state.default_percentages[chat_id] = value
        await update.message.reply_text(f"Default allocation set to {value}% of available margin.")

    async def cmd_rsi(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not update.message:
            return
        symbol = context.args[0].upper() if context.args else (self.state.config.enabled_symbols[0])
        lines = [f"RSI snapshot for {symbol}:"]
        for timeframe in ("1h", "2h", "4h", "8h", "12h", "1D", "1W"):
            try:
                value = await self.state.client.fetch_rsi(symbol, timeframe)
            except LighterAPIError as exc:
                await update.message.reply_text(f"Failed to fetch RSI: {exc}")
                return
            lines.append(f"• {timeframe}: {value:.2f}")
        await update.message.reply_text("\n".join(lines))

    # ------------------------------------------------------------------
    # Background jobs
    # ------------------------------------------------------------------

    async def _poll_rsi_job(self, context: CallbackContext) -> None:
        if not self.state.subscriptions:
            return
        try:
            signals = await self.state.rsi_monitor.poll()
        except LighterAPIError as exc:
            await context.bot.send_message(
                chat_id=next(iter(self.state.subscriptions)),
                text=f"⚠️ Failed to poll RSI data: {exc}",
            )
            return
        for signal in signals:
            await self._broadcast_signal(signal, context)

    async def _poll_trades_job(self, context: CallbackContext) -> None:
        await self.state.trade_monitor.poll()

    # ------------------------------------------------------------------
    # Signal processing
    # ------------------------------------------------------------------

    async def _broadcast_signal(self, signal: RsiSignal, context: CallbackContext) -> None:
        try:
            account = await self.state.client.fetch_account()
        except LighterAPIError as exc:
            for chat_id in self.state.subscriptions:
                await context.bot.send_message(chat_id=chat_id, text=f"Failed to fetch account: {exc}")
            return

        for chat_id in self.state.subscriptions:
            session = self.state.sessions.create(
                chat_id=chat_id,
                signal=signal,
                account=account,
                ttl_seconds=self.state.config.notification_ttl_seconds,
            )
            keyboard = self._build_keyboard(session.session_id)
            default_pct = self.state.default_percentages.get(chat_id)
            suggestion = f"Suggested: {default_pct}%" if default_pct else "Choose an amount."
            text = (
                f"{signal.symbol}: {signal.cross.direction_text} cross {signal.cross.threshold_value}!\n"
                f"Timeframe: {signal.timeframe} (RSI {signal.previous_value:.2f} → {signal.current_value:.2f})\n"
                f"Signal time: {signal.formatted_time}\n"
                f"Current Amount: ${session.account.available_margin:,.2f}\n"
                f"Use Amount? {suggestion}"
            )
            message = await context.bot.send_message(
                chat_id=chat_id,
                text=text,
                reply_markup=keyboard,
            )
            self.state.sessions.set_message_id(session.session_id, message.message_id)
            context.job_queue.run_once(
                self._expire_notification,
                when=self.state.config.notification_ttl_seconds,
                data=session.session_id,
                name=f"expire-{session.session_id}",
            )

            # Auto execute if default percentage is configured
            if default_pct:
                await self._execute_percentage(
                    session.session_id,
                    default_pct,
                    context,
                    auto=True,
                )

    def _build_keyboard(self, session_id: str) -> InlineKeyboardMarkup:
        rows = []
        row: list[InlineKeyboardButton] = []
        for pct in PercentageOptions:
            row.append(InlineKeyboardButton(f"{pct}%", callback_data=f"p:{session_id}:{pct}"))
            if len(row) == 3:
                rows.append(row)
                row = []
        if row:
            rows.append(row)
        rows.append([InlineKeyboardButton("Cancel", callback_data=f"c:{session_id}")])
        return InlineKeyboardMarkup(rows)

    async def _expire_notification(self, context: CallbackContext) -> None:
        session_id = context.job.data
        session = self.state.sessions.get(session_id)
        if not session or session.expired:
            return
        session.mark_expired()
        if session.message_id:
            try:
                await context.bot.edit_message_reply_markup(
                    chat_id=session.chat_id,
                    message_id=session.message_id,
                    reply_markup=None,
                )
            except BadRequest:
                pass
        await context.bot.send_message(
            chat_id=session.chat_id,
            text="This notification expired!",
        )

    async def on_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not update.callback_query:
            return
        query = update.callback_query
        data = query.data or ""
        await query.answer()
        parts = data.split(":")
        if not parts:
            return
        action = parts[0]
        if action == "p" and len(parts) == 3:
            session_id, pct_text = parts[1], parts[2]
            try:
                percentage = int(pct_text)
            except ValueError:
                return
            await self._execute_percentage(session_id, percentage, context, query)
        elif action == "c" and len(parts) == 2:
            session_id = parts[1]
            await self._cancel_session(session_id, context, query)

    async def _execute_percentage(
        self,
        session_id: str,
        percentage: int,
        context: CallbackContext,
        query=None,
        *,
        auto: bool = False,
    ) -> None:
        session = self.state.sessions.get(session_id)
        if not session:
            if query:
                await query.edit_message_text("Session no longer exists.")
            return
        if not session.is_active():
            session.mark_expired()
            if query:
                await query.edit_message_text("This notification expired!")
            else:
                await context.bot.send_message(chat_id=session.chat_id, text="This notification expired!")
            return
        try:
            instruction = await self.state.trade_manager.build_instruction(
                session.signal, session.account, percentage
            )
            response = await self.state.client.open_trade(instruction)
        except (ValueError, LighterAPIError) as exc:
            message = f"Failed to open trade: {exc}"
            if query:
                await query.edit_message_text(message)
            else:
                await context.bot.send_message(chat_id=session.chat_id, text=message)
            return

        amount = instruction.amount_usd
        session.mark_expired()
        self.state.sessions.update_selection(session_id, percentage, amount, response.trade_id)
        if session.message_id and not query:
            try:
                await context.bot.edit_message_reply_markup(
                    chat_id=session.chat_id,
                    message_id=session.message_id,
                    reply_markup=None,
                )
            except BadRequest:
                pass
        self.state.trade_monitor.watch(response.trade_id, session_id)
        summary_lines = [
            f"✅ Trade opened ({instruction.side.value.upper()})",
            f"Amount: ${amount:,.2f}",
            f"Leverage: {instruction.leverage}x",
            "Take profit targets:",
        ]
        for tf, tp in instruction.take_profits.items():
            summary_lines.append(f"• {tf}: {tp * 100:.1f}%")
        summary_lines.append(f"Stop loss: {instruction.stop_loss * 100:.1f}%")
        summary_lines.append(f"Trade ID: {response.trade_id}")
        if auto:
            summary_lines.append(f"(Auto-executed using default {percentage}% allocation)")
        text = "\n".join(summary_lines)
        if query:
            await query.edit_message_text(text)
        else:
            await context.bot.send_message(chat_id=session.chat_id, text=text)

    async def _cancel_session(self, session_id: str, context: CallbackContext, query=None) -> None:
        session = self.state.sessions.get(session_id)
        if not session:
            if query:
                await query.edit_message_text("Session no longer exists.")
            return
        if session.expired:
            if query:
                await query.edit_message_text("This notification expired!")
            return
        session.mark_cancelled()
        if session.message_id and not query:
            try:
                await context.bot.edit_message_reply_markup(
                    chat_id=session.chat_id,
                    message_id=session.message_id,
                    reply_markup=None,
                )
            except BadRequest:
                pass
        if query:
            await query.edit_message_text("No action taken. Signal cancelled.")
        else:
            await context.bot.send_message(chat_id=session.chat_id, text="No action taken. Signal cancelled.")

    async def _handle_trade_closed(self, result: TradeResult, session_id: str) -> None:
        session = self.state.sessions.get(session_id)
        chat_id = session.chat_id if session else next(iter(self.state.subscriptions), None)
        if chat_id is None or not self._application:
            return
        message = (
            f"📊 Trade closed ({result.side.value.upper()})\n"
            f"Symbol: {result.symbol}\n"
            f"Amount: ${result.amount_usd:,.2f}\n"
            f"PnL: ${result.pnl:,.2f} ({result.pnl_percentage:.2f}%)\n"
            f"Closed at: {result.closed_at.strftime('%Y-%m-%d %H:%M:%S UTC')}"
        )
        await self._application.bot.send_message(chat_id=chat_id, text=message)
        if session_id:
            self.state.sessions.remove(session_id)


async def run_bot(config_path: str | None = None) -> None:
    config = load_config(config_path)
    bot = TelegramLighterBot(config)
    await bot.run()


def main() -> None:
    asyncio.run(run_bot())


if __name__ == "__main__":
    main()
