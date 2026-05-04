# goggins-bot

Telegram accountability bot. Fitness, nutrition, habits, gym tracking. Claude-powered conversation. Escalating consequences for missed days.

**Stack:** Python 3.11 · python-telegram-bot v21 · Supabase · Anthropic Claude API · Railway

---

## FIRST RUN CHECKLIST

Work through this top to bottom. Don't skip steps.

### Step 1 — Set up environment variables

```bash
cp .env.example .env
```

Open `.env` and fill in all 7 values:

| Variable | Where to get it | Notes |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | BotFather → `/newbot` → copy token | Looks like `7123456789:AAF...` |
| `TELEGRAM_CHAT_ID` | Message @userinfobot → copy your User ID | A plain integer, not a phone number |
| `SUPABASE_URL` | Supabase dashboard → Settings → API → Project URL | Looks like `https://xyz.supabase.co` |
| `SUPABASE_SERVICE_KEY` | Supabase dashboard → Settings → API → **service_role** key | Use the **SECRET** key, NOT the publishable/anon key. The anon key will fail silently. |
| `ANTHROPIC_API_KEY` | console.anthropic.com → API Keys | |
| `TIMEZONE` | Any tz name — default: `America/New_York` | Full list: https://en.wikipedia.org/wiki/List_of_tz_database_time_zones |
| `USER_NAME` | Your first name | Used in escalation messages to contacts |

### Step 2 — Install dependencies

```bash
pip install -r requirements.txt
```

Expected output: several packages install. No errors. If you see errors on `python-telegram-bot`, make sure you're on Python 3.11+.

### Step 3 — Run the bot

```bash
python main.py
```

Expected output:
```
2026-05-04 08:00:00 INFO bot.scheduler: Scheduler configured
2026-05-04 08:00:00 INFO __main__: Bot started. Timezone: America/New_York. User: George
2026-05-04 08:00:00 INFO __main__: Starting polling...
```

If you see `KeyError: 'TELEGRAM_BOT_TOKEN'` — your `.env` file is not filled in or not in the same directory as `main.py`.

### Step 4 — Send a test message

Open Telegram and send your bot: `took vitamins and creatine`

Expected: bot replies in Goggins-style voice within 5 seconds, confirming the log.

If nothing happens after 10 seconds: check that `TELEGRAM_CHAT_ID` is your own user ID (get it from @userinfobot), not a group ID or phone number.

### Step 5 — Test the morning message

Send: `/test_morning`

Expected: a 5-8 sentence morning kickoff message referencing your current streak and today's targets.

### Step 6 — Test the evening recap

Send: `/test_evening`

Expected: a full day dashboard with ✓/✗ on supplements and habits, nutrition totals, and one specific thing to fix tomorrow.

### Step 7 — Set your first goals

```
/goal protein 150 g/day
/goal calories 2800 kcal/day
/goal water 100 oz/day
```

### Step 8 — Add an escalation contact (optional but recommended)

1. Have the contact message @userinfobot to get their chat ID
2. They need to start a conversation with your bot first (have them message it once)
3. Run: `/add_contact FirstName 987654321 2`

Tier 2 = texted on 2nd consecutive miss. Tier 3 = texted on 3rd+ miss.

---

## Troubleshooting

**Bot not responding at all**
- Is `python main.py` still running in your terminal? It must stay running.
- Check that `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` are correct.
- The bot only responds to the user ID in `TELEGRAM_CHAT_ID` — messages from any other account are silently ignored.

**`KeyError: 'TELEGRAM_BOT_TOKEN'`**
- Your `.env` file is missing or has a typo. Make sure there are no spaces around the `=` sign.

**Supabase writes failing silently**
- You are probably using the `anon` key instead of the `service_role` key. The anon key is subject to Row Level Security policies. The service_role key bypasses them. Copy the **service_role** key from Supabase → Settings → API.

**`ModuleNotFoundError`**
- Run `pip install -r requirements.txt` again. Make sure you're in the `goggins-bot/` directory.

**Scheduled messages not arriving**
- Scheduled messages only work while `python main.py` is running. For 24/7 delivery, deploy to Railway.
- Check your `TIMEZONE` env var. All scheduled times are in that timezone. Railway itself runs in UTC — the bot handles the conversion.

**Claude replies are generic / not referencing data**
- Make sure you have at least a few days of data logged in Supabase. The bot's tone is driven by real data. Empty tables → generic responses.

**Photo analysis not working**
- Make sure the `photos` storage bucket exists in Supabase → Storage → New bucket → name it `photos` → set to Private.

---

## What the Bot Tracks

**Supplements:** vitamins, creatine, fish oil

**Nutrition (via natural language or photo):** protein_grams, carbs_grams, fats_grams, total_calories, caffeine_mg, caffeine_cutoff_time, first_meal_time, last_meal_time

**Water:** cumulative oz per day

**Calisthenics:** pushups, pullups, dips, squats, calves, situps, lunges — per entry, totals computed

**Gym sessions:** sets × reps × weight, estimated 1RM (Epley formula), PR detection

**Cardio:** type, duration, distance

**Subjective:** sleep_score, energy_score, mood_score, soreness_score (all 1-10)

**Habits:** made_bed, brushed_teeth_morning, brushed_teeth_night, cold_shower, sauna, stretched, kept_word_to_self, sunlight_minutes, meditation_minutes, reading_minutes, screen_time_hours, alcohol_drinks

**Body:** bodyweight_lbs, progress photos (stored in Supabase Storage)

---

## Scheduled Messages (all times in your TIMEZONE)

| Time | Message |
|---|---|
| 8:00 AM daily | Morning kickoff — streak, sleep, today's target |
| 1:00 PM daily | Midday — calls out gaps in morning logging |
| 4:00 PM daily | Afternoon push — gym/calisthenics if not done |
| 9:00 PM daily | Evening dashboard — full day recap |
| 11:30 PM daily | Escalation check |
| Monday 7:00 AM | Weekly mission |
| Sunday 8:00 AM | Body photo prompt |
| Sunday 9:30 PM | Weekly recap with full stats |
| 1st of month 7:00 AM | Monthly mission |
| Last day of month 9:30 PM | Monthly audit |

---

## Gym Mode

Enter: say `starting chest day`, `at the gym`, or `warming up`

While active, every message is parsed as a set first:
- `bench 185x5` — set logged, 1RM calculated (Epley: weight × (1 + reps/30)), PR check
- `ohp 95x8x8x6` — three sets logged
- `water break` — falls through to normal parsing

Exit: say `done`, `finished`, or `out`

---

## Commands

```
/status         full breakdown (same as "how am i doing")
/freeze         pause escalation for 1 day (1 per month max)
/test_morning   fire morning message now
/test_evening   fire evening message now
/add_contact    add escalation contact
/goal           set or view goals
/gym_status     see current active session
/cancel_gym     force-exit gym mode
```

---

## Railway Deployment

1. Push this folder to a GitHub repo (`.env` is in `.gitignore` — it will not be pushed)
2. Go to railway.app → New Project → Deploy from GitHub repo
3. In the service → Variables tab, add all 7 env vars
4. Railway reads the `Procfile` and runs `worker: python main.py`
5. Check Deployments → View Logs to confirm it started

**Set service type to Worker, not Web.** There is no HTTP server.
