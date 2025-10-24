# Telegram Lighter Bot

A Telegram bot that listens to RSI crossover events from the Lighter trading API and helps you confirm or automatically execute trades with pre-defined take-profit and stop-loss rules.

## Features

- Polls 1h, 2h, 4h, 8h, 12h, 1D, and 1W RSI values for configured tokens.
- Sends interactive Telegram notifications when RSI crosses 66 or 34 in either direction.
- Inline keyboard to select position sizing (10% – 100%) or cancel within 30 minutes.
- Automatically starts long/short trades with leverage, take-profit ladders, and 20% stop-loss based on the crossing type.
- Optional auto-execution with a per-chat default percentage via `/setdefault`.
- Trade completion notifications that summarise realised PnL.
- Handy commands to manage subscriptions, inspect balances, and fetch on-demand RSI values.

## Getting started

### 1. Clone and prepare the project

```bash
git clone https://github.com/your-account/telegramLighterBot.git
cd telegramLighterBot
```

### 2. Install dependencies

#### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

#### Windows (PowerShell)

```powershell
py -3 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e .
```

Python 3.10 以上を推奨します。仮想環境は作業フォルダーごとに作成すると依存関係の衝突を避けられます。

### 3. Configure credentials

Create a `settings.toml` file (or export environment variables) with your Telegram bot token, Lighter API key, and the tokens you want to monitor:

```toml
[settings]
telegram_token = "123456:bot-token"
lighter_api_key = "lighter-api-key"
lighter_base_url = "https://api.lighter.com"
poll_interval_seconds = 300
notification_ttl_seconds = 1800
leverage = 10
tokens = [
  { symbol = "BTCUSDT" },
  { symbol = "ETHUSDT" }
]
```

Alternatively, set the following environment variables:

- `TELEGRAM_BOT_TOKEN`
- `LIGHTER_API_KEY`（Lighter ダッシュボードで発行された API キー。公開鍵と同じ値が提供されている場合はそのまま設定します）
- `LIGHTER_BASE_URL` (optional)
- `POLL_INTERVAL`
- `NOTIFICATION_TTL`
- `DEFAULT_LEVERAGE`
- `MONITOR_TOKENS` (comma separated list)

### 4. Run the bot

#### macOS / Linux

```bash
python -m lighter_bot.telegram_bot
```

#### Windows (PowerShell)

```powershell
python -m lighter_bot.telegram_bot
```

初回起動時に `data/` ディレクトリが存在しない場合は自動的に作成され、購読チャット ID やトレード履歴を保存します。Bot を終了する場合はターミナルで `Ctrl+C` を押してください。

## RSI rules & trade logic

| Crossing type | Direction | Trade | Take profits | Stop loss |
| ------------- | --------- | ----- | ------------ | --------- |
| Up through 66 | Below → Above | Long | 1h 3%, 2h 5%, 4h 7%, 8h 9%, 12h 12%, 1D 15%, 1W 17% | 20% |
| Down through 66 | Above → Below | Short | 1h 5%, 2h 8%, 4h 12%, 8h 15%, 12h 20%, 1D 30%, 1W 50% | 20% |
| Down through 34 | Above → Below | Short | 1h 3%, 2h 5%, 4h 7%, 8h 9%, 12h 12%, 1D 15%, 1W 17% | 20% |
| Up through 34 | Below → Above | Short | 1h 5%, 2h 8%, 4h 12%, 8h 15%, 12h 20%, 1D 30%, 1W 50% | 20% |

Leverage defaults to 10× but is capped by the max leverage returned from Lighter for each market.

## Telegram commands

- `/start` or `/subscribe` – subscribe the chat to RSI notifications.
- `/unsubscribe` – stop receiving notifications.
- `/help` – show available commands.
- `/tokens` – list the monitored tokens.
- `/account` – fetch the latest balance and available margin.
- `/status` – list active (non-expired) RSI signals.
- `/setdefault <percentage>` – remember a default allocation for auto-execution.
- `/rsi <symbol?>` – fetch real-time RSI values for all timeframes for a symbol (defaults to the first configured token).

## 通知が届くチャットについて

- Bot は `/start` または `/subscribe` コマンドを受け取ったチャットの ID を `data/subscribers.json` に保存し、そのチャットにのみ RSI 通知を送ります。
- プライベートチャットの場合は Bot との 1 対 1 会話で `/start` を送るだけで購読が開始します。グループでも Bot を追加して同コマンドを送れば全員が通知を受け取れます。
- 既存チャットを手動で登録したい場合は、Bot を停止した状態で `data/subscribers.json` にチャット ID を追記し、再起動時に読み込ませてください。
- 登録解除は `/unsubscribe` で即座に反映され、以降そのチャットには通知されません。

## Telegram で通知を受け取るまでの詳細ガイド

以下は、Bot の作成から RSI 通知を受信し、トレードが完了して損益レポートを確認するまでの具体的な流れです。Bot を運用する管理者と
通知を受け取るトレーダーが別人でも、同じ手順でチャットを登録できます。

### 1. Telegram Bot を作成する

1. Telegram で `@BotFather` を検索し、チャットを開始します。
2. `/newbot` を送信し、案内に従って Bot の表示名とユーザー名（`...bot` で終わる一意の名前）を指定します。
3. BotFather から発行される **HTTP API トークン** を控え、`settings.toml` の `telegram_token` または環境変数 `TELEGRAM_BOT_TOKEN` に設定します。

### 2. Lighter API キーと監視対象を設定する

1. Lighter のダッシュボードで PublicKey/API キーを発行します。
2. 取得した値を `settings.toml` の `lighter_api_key`（または環境変数 `LIGHTER_API_KEY`）として設定します。ベース URL を変更したい場合は `lighter_base_url` も併せて指定してください。
3. 監視したいシンボルを `tokens` 配列に追加します。例: `[{ symbol = "BTCUSDT" }, { symbol = "ETHUSDT" }]`。

### 3. Bot を起動する

1. Python 仮想環境を有効化したターミナルで `python -m lighter_bot.telegram_bot` を実行します。
2. 起動直後に `Bot started` ログと監視対象シンボルの一覧が表示されれば準備完了です。長期運用する場合は `nohup` や `systemd` などで常駐化します。

### 4. Telegram で通知を購読する

1. Telegram アプリで作成した Bot のユーザー名を検索し、チャットを開きます。
2. プライベートチャットなら `/start` を送るだけで購読が登録されます。グループに Bot を追加する場合は、Bot をメンバーとして追加したあと `/start` または `/subscribe` を送信してください。
3. 購読登録が成功すると Bot から `Subscribed` メッセージが返り、以降 RSI シグナル通知を受け取れます。

### 5. RSI 通知を確認して意思決定する

1. RSI が 34/66 をクロスすると次の情報を含む通知が届きます。
   - シンボル名とクロスタイプ（Up/Down × 34/66）
   - 現在の口座残高（`Current Amount`）
   - 10%〜100% のインラインボタンとキャンセルボタン
2. 30 分以内にパーセンテージを選択すると、その割合で利用可能証拠金を自動計算し、レバレッジ 10x（シンボルごとの上限以内で調整）でポジションを建てます。キャンセルを選ぶと「No Action」で通知が終了します。
3. 30 分間操作しなかった場合は `This Notion Expire!` という失効メッセージが届き、以降その通知のボタンを押しても同じメッセージが返ります。

### 6. トレード終了後のフォローアップ

1. Lighter で建玉がクローズされると、Bot が損益情報（勝敗、約定価格、PnL など）を同じチャットに送信します。
2. 毎回手動で割合を選びたくない場合は、`/setdefault 40` のようにデフォルト割合を設定しておくと、通知と同時に指定割合で自動発注されます（通知自体は届き、内容を確認できます）。
3. 通知が不要になったときは `/unsubscribe` を送って購読解除してください。再び通知を受けたい場合は `/subscribe` を送るだけで再登録できます。

## Recommended enhancements

- **Snooze mode:** temporarily pause notifications for a symbol or timeframe to reduce noise during known events.
- **Trade journal export:** push each completed trade to a Google Sheet or Notion database for easier record keeping.
- **Risk limits:** enforce daily max loss / number of trades before auto-disabling the bot for the rest of the day.

These additions can be layered on top of the current architecture by extending the job queue or persisting additional state in `data/`.

## Development tips

- Enable linting with Ruff: `pip install .[dev] && ruff check .`
- The bot stores subscriber chat IDs in `data/subscribers.json`.
- All API requests go through `lighter_bot/lighter_client.py` to keep the integration testable and isolated.
