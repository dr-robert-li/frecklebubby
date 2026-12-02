# AI functions

This guide describes the AI model, the day and night plan, sleep training, the sleep model, voice commands, the
cry helper and the knowledge library.

## The AI model

The `llama` container runs [llama.cpp](https://github.com/ggml-org/llama.cpp) with one fixed model:
**Gemma 4 E4B** (`unsloth/gemma-4-E4B-it-GGUF`, Q4_K_M, about 5 GB), licence Apache-2.0. It runs on the CPU. No GPU
is necessary.

Speed measured on a 16-thread CPU with no GPU (about 29 tokens, or word parts, per second):

| Task | Time |
|---|---|
| Log from plain words | 2 to 5 s |
| Assistant answer | 4 to 10 s |
| Sleep plan in words | about 1 minute |

A slower computer takes longer. When the model is not available, all trackers still work. Only the AI functions
say "The assistant is not available now".

**NVIDIA GPU**: to run the model server on the GPU, put `COMPOSE_FILE=compose.yaml:compose.gpu.yaml` in `.env`.
You need the NVIDIA Container Toolkit with CDI. Tested on arm64.

**Use another model server.** Any server with an OpenAI-compatible `/v1/chat/completions` endpoint works (for
example a llama.cpp or vLLM server with a GPU). Open **Settings > AI model**, enter the server URL (ending in
`/v1`), the model name and the key if the server needs one. Select **Save**, then **Test connection**. These
settings are per family. The defaults come from `LLM_BASE_URL`, `LLM_MODEL` and `LLM_API_KEY` in `.env`. The model
must support JSON schema output (`response_format`), as llama.cpp does.

## Day and night plan

**Assistant > Sleep plan** shows one typical 24 hours for your child as a timeline from the morning: sleep blocks
(each nap and the night sleep, with a start and an end). The plan has no feed times: a baby feeds at signs of
hunger, not by the clock. A note below the plan gives the usual number of feeds from the logs. The app
calculates the plan. The AI model does not make the times.

- **The start point is your child's own logs** of the last 14 days. Each time is the middle value (the median) of
  those days, so one unusual day does not change the plan. Sleep data has a long tail: some nights are very
  different, and they must not move the plan.
- **From 5 complete days, the start point is only your child's times.** With 1 to 4 days the plan mixes them with
  typical times for the age, and it says so on each row. With no logs it shows typical times for the age.
- **Small steps toward best practice.** The plan uses the three bands of the National Sleep Foundation for the
  age: recommended, "may be appropriate" (the experts did not agree), and not recommended. One band is different:
  at 4 to 11 months the recommended range is 12 to 16 hours (American Academy of Sleep Medicine, WHO). The ranges
  are for 24 hours. From 3 years a nap is included if the child has one. The page says what
  changed and why ("Steps and checks in this plan"). The next plan starts from the new logs. So the plan follows
  what your family really does, and it does not make large changes.

  | The logs show | The plan |
  |---|---|
  | Less sleep than "may be appropriate" | Adds a quarter of the gap, from 15 to 60 minutes. Says to speak to a doctor or nurse |
  | Less than recommended, inside "may be appropriate" | Adds 15 minutes |
  | Inside the recommended range | No change |
  | More than recommended, inside "may be appropriate" | No change, one note |
  | More than "may be appropriate" | No change. Says to check the logs for a timer that was not stopped, then to speak to a doctor or nurse, with the warning signs |

  Added sleep goes to bedtime first (15 minutes earlier at most in one plan), then to the naps.
- **Sleep is never cut.** No study shows harm from long sleep in children under 5, and no source says to cut the
  sleep of a healthy child. Long sleep can be a sign of illness, so the page says to get the child checked.
- **Naps from 2 years: the plan takes no side.** It does not tell you to stop a nap or to keep one. It never
  makes a nap shorter, and it never adds the length of a nap to the night.
- **A long or late nap from 2 years gets a note, not a step.** The app has its own trigger: a nap longer than
  2 hours or one that ends after 15:00, with a night that starts after 20:30 or is shorter than 10 hours from
  bedtime to wake time. These limits are not research findings and not advice, and the page does not show them.
  The note says what the logs show, and that after about 2 years a nap can go with a later and shorter night
  sleep. This comes from a review of studies with evidence of low quality (Thorpe 2015). An earlier or shorter nap
  is one thing to try if the late night is a problem for your family.
- **The end of napping is gradual, and a nap can come back.** From 2 years the plan counts the days with a nap
  in the logs of the last 14 days (4 logged days or more are necessary). No state is stored: a nap comes back
  when the logs show it again.

  | Days with a nap | The plan |
  |---|---|
  | 8 in 10 or more (about 6 days a week) | The nap is in the plan |
  | From 1 in 4 (about 2 days a week) to fewer than 8 in 10 | The nap is in the plan with the tag "some days", at the usual nap time of the days with a nap. One note: on a day with no nap, bedtime can be up to 30 minutes earlier (Lassonde 2016) |
  | Fewer than 1 in 4 | No nap in the plan |

  The sleep in 24 hours counts a nap for some days by its share of the days.
- **Number of naps.** The page shows your child's number next to the typical number for the age. The plan takes
  no step toward it: no source recommends a number of naps. With no logs and no sleep norms file, the plan shows
  3 naps to 5 months, 2 naps from 6 to 11 months and 1 nap from 12 months.
- **Nap length from 2 years with few logs.** The value for the age is the mean of the Zurich study (108, 102 and
  90 minutes at 2, 3 and 4 years). It stays in the common range: about 1 to 2 hours from 2 to 4 years, and about
  1 to 1.5 hours from 4 to 5 years.
- **The night for the age from 2 years** is the time from bedtime to wake time (Blair 2012, Iglowstein 2003). It
  is not measured sleep. The page says so when it shows this value. Your child's own logged sleep keeps its name.
- **The plan has no feed rows.** NHS and AAP say to feed a baby at signs of hunger. A note gives the usual number
  of feeds in 24 hours from your child's own logs, and how many of them are at night.
- **At least 8 feeds in 24 hours** is a recommended floor for the first weeks only (NHS, AAP, CDC). It is not a
  measured value. The app applies it to a baby younger than 6 weeks. When the logs of such a baby show fewer than
  8 feeds, the page shows a check text. The text gives the signs of enough milk: wet
  nappies (about 6 a day from day 5) and weight gain. It says to feed sooner when the baby shows signs of hunger,
  and to speak to a midwife, health visitor, doctor or nurse when in doubt. It also gives this line: more than 10%
  weight loss, or birth weight not back by 3 weeks: see a health professional (NICE NG75).
- **Feeds in 24 hours, the common range.** Younger than 6 weeks: 8 to 12, with the label "Recommended". From 6 weeks to 6 months: 4 to 13, the measured range of breastfeed sessions (Kent et al. 2006,
  71 babies, mean 7.9). One session is one feed: the two breasts count as one. From 6 months the page shows no
  range. The page does not mark your child's number as outside this range.
- **Formula.** When more than half of the logged feeds are bottles with the content "Formula", the range is: 8 to
  12 in the first month, 6 to 8 from 1 month, and 4 to 5 at 6 months (CDC and AAP). The floor of 8 then ends at 1
  month. A bottle with no content logged does not count as formula: the app does not guess.
- **A long time at night with no feed, in the first 4 weeks.** When the logs of a baby younger than 4 weeks show
  more than 5 hours between two feeds at night, on half of the logged days or more, the page shows the note to wake
  the baby for a feed. The sources say about 4 to 5 hours (AAP).
- **Days with many feeds.** When each of the last 2 complete days has 1.5 times the usual number of feeds or more,
  and 3 feeds or more above it, the page shows a note. The usual number is the middle value of the days before.
  The plan keeps the usual day. The rule uses only your child's logs: it has no clock hour and no age, and the
  app does not name a cause. Only for a child younger than 6 months.
- **Feeds close together.** The rule of the app: 3 feed starts or more, each 60 minutes or less after the one
  before. Two starts that are 20 minutes or less apart are the two sides of one feed. This definition is the
  convention of the app. It is not a research definition: the guidance has no definition with numbers. When the
  logs show this on half of the days with logged feeds or more, the page shows a note. The note says in which part
  of the day it most often is in your child's logs.
  Only for a child younger than 6 months.
- **Night feeds have no end age.** The plan has no rule that ends the night feeds at an age. The logs give the
  number.
- **A baby younger than 4 months: the logs decide between two plan types.** The first type is one typical day as
  a chain of cycles from the baby's usual morning wake: wake, awake time, sleep, and again, for 24 hours.
  Each length is the baby's own middle value for that part of the day (the 24 hours are in 4 parts of 6 hours).
  When the day of the plan has too little sleep, one sleep (or two, for a large step) starts 15 minutes
  earlier. The second type is naps and a night block. A baby gets it when the logs show a long night: a night of
  8 hours or more, with one sleep of 5 hours or more in it. With too few nights in the logs (fewer than 3), a
  baby younger than 12 weeks gets the chain, and an older baby gets naps and a night block. From 4 months (122
  days) each child gets naps and a night block. The note of the chain says what the logs show for a baby of 12
  weeks or more. The stages come from the research: no separate night before about 10 to 12 weeks, and a set day
  and night from 4 months.
- **The night sleeps of the chain have their length by position.** The app looks at the complete nights of the
  logs that have 2 night sleeps or more. It finds the longest sleep of each night: its usual length (the middle
  value) and its usual position (the most common one: first, second, and so on). In the plan, the night sleep at
  that position gets that length. The other night sleeps get the usual length of the other night sleeps. With
  fewer than 3 such nights, the long sleep is the first night sleep for a baby of 30 days or more, and the page
  says that this is a start point and not a rule. Its length for the age is the published value (Sadeh et al.
  2009). The research does not show the position of the longest sleep as a finding, and the app does not say so.
  A baby younger than 30 days with too few logs has no long sleep in the plan. With no logs, the other night
  sleeps have the typical length of a sleep in the day.
- **Longest sleep at night.** The page shows your child's longest logged sleep of the night. The value for the
  age is the longest sleep with no waking from a questionnaire study (Sadeh et al. 2009). It shows with a range:
  the mean minus 1 standard deviation to the mean plus 1 standard deviation. Examples: about 3.2 to 6.8 hours to
  3 months, 4.6 to 9.5 hours at 3 to 5 months, and 5.2 to 10.6 hours at 6 to 11 months. The page does not mark
  your child's number as outside this range: short wakings are often not logged, so a logged sleep can be longer.
- **Night wakes.** The plan has no rule that removes night wakes at an age, and no rule that adds them. The logs
  give the number. The value for the age from 3 to 12 months is about 1 wake, in a range of 0 to 3 (Galland et
  al. 2012). The research shows a lower number only after 12 months.
- **The feeding method does not change a sleep length.** Breast milk or formula changes only the common range of
  the feeds.
- **A grid of 15 minutes.** All times of the plan are on the quarter hour.
- **A fit check.** The calculator knows two patterns: naps with a night, and (a young baby) sleeps round the
  clock. When the logs do not fit (for example the app finds no night sleep, or the number of naps is different
  each day), the page says so. The plan is then a rough guide, and it takes no steps. For a baby younger than
  6 months a changing number of naps is normal, so it is not a reason for a rough guide.
- **The app counts only what is logged.** If you do not log each sleep and each feed, the plan sees too little
  and makes steps that are not necessary. Log them, and the plan needs fewer changes.
- **Your child's numbers** (sleep in 24 hours, sleep at night, wakes and feeds at night) show next to the range
  for the age, in the same row. The label of the range is "Recommended" only when a guideline recommends it: sleep
  in 24 hours from 4 months (AASM 2016), and the floor of feeds in the first weeks. Each other range has the label
  "Typical at this age": it is a measured range, not a target. A row shows a sentence on what to do only when your
  child's number is outside the range. The steps of the plan use only the recommended ranges of the guideline
  bodies.
- **Younger than 12 weeks: sleep on demand.** The first note of the plan says that the baby has no fixed sleep
  pattern yet, and to let the baby sleep at signs of tiredness. The awake time between sleeps comes only from the
  baby's own logs: the page shows no awake range for the age.
- **The rules change with the age**, in 7 age bands from birth to 5 years. For example: the change from 2 naps to
  1, and "nap on some days" from about 3 years.
- **Sleep plan in words** is optional. Select **Write a sleep plan** below the plan (after the first time:
  **Write new sleep plan**). The AI model gets the calculated plan and writes a short summary and tips with
  sources. It cannot change the times.
- **API and MCP**: `GET /api/v1/children/{id}/sleep/regime` and the MCP tool `get_day_and_night_plan`.

Where the numbers for the age come from (the app stores the numbers and a link, not the text of the papers):

| What | Source |
|---|---|
| Wake time, naps, wake windows, bedtime, to 24 months | The sleep norms file: this project's own calculation from the app logs of Liu et al. 2019 (see below). The paper does not give these values |
| Longest sleep at night with no waking, with the range (mean ± 1 SD), to 3 years | Sadeh et al. 2009, Journal of Sleep Research 18:60-73 |
| Night wakes from 3 to 12 months: about 1, range 0 to 3 | Galland et al. 2012, Sleep Medicine Reviews 16:213-222 |
| Night wakes to 3 months and from 12 months, with the 10th and 90th percentile | Paavonen et al. 2020, Sleep Medicine 69:145-154 |
| Night feeds at 6 to 12 months | Brown and Harries 2015, Breastfeeding Medicine 10:246-252 |
| Total sleep by age, with the reference range | Galland et al. 2012, Sleep Medicine Reviews 16:213-222 |
| Bedtime and wake time from 2 years, with limits | Blair et al. 2012, Sleep 35:353-360 |
| Naps and night sleep from 2 years | Iglowstein et al. 2003, Pediatrics 111:302-307; Staton et al. 2020, Sleep Medicine Reviews 50:101247 |
| Sleep in 24 hours: recommended, may be appropriate, not recommended (the steps use these) | National Sleep Foundation 2015 (Hirshkowitz et al.), Table 2; at 4 to 11 months the recommended range of Paruthi et al. 2016, Journal of Clinical Sleep Medicine 12:785-786 |
| A nap and the night sleep after about 2 years (a direction only) | Thorpe et al. 2015, Archives of Disease in Childhood 100:615-622 |
| The night after a day with no nap | Lassonde et al. 2016, Neurobiology of Sleep and Circadian Rhythms 1:19-26 |
| At least 8 feeds in 24 hours, in the first weeks | NHS, Breastfeeding: the first few days; CDC, How Much and How Often to Breastfeed; AAP (HealthyChildren.org), How Often to Breastfeed |
| Feeds in 24 hours from 6 weeks to 6 months | Kent et al. 2006, Pediatrics 117:e387-e395 |
| Feeds in 24 hours with formula | CDC, How Much and How Often to Feed Infant Formula |
| About 4 to 5 hours at night with no feed, in the first weeks | AAP (HealthyChildren.org), How Often to Breastfeed; Amount and Schedule of Baby Formula Feedings |
| Wet nappies as a sign of enough milk | NHS, Breastfeeding: is my baby getting enough milk? |
| Weight loss of more than 10%, and birth weight back by 3 weeks | NICE guideline NG75, Faltering growth, 2017 |
| Days with many feeds, and feeds close together | NHS (Best Start in Life), Cluster feeding; CDC, How Much and How Often to Breastfeed |

No published numbers exist for these, so only your child's own logs decide them: wake windows from 2 years, the
number of night feeds before 6 months, the time to stop a night feed, and the time to drop a nap. Night wakes
that a device measures (about 4 a night at 2 to 5 years) are not the same as wakes that a parent sees (about 1),
so the app uses only numbers from parent reports.

The file with the numbers is `src/frecklebubby/data/sleep_regime.json`. The calculation is in
`src/frecklebubby/services/regime.py`.

## Sleep training (an option)

Some parents want sleep training and some do not. So it is an option, off by default, for each child:
**Assistant > Sleep plan > Sleep training**. With the mode off, the day and night plan works as before. When a
training holds, it shows in the logs of the last 14 days, and the plan follows those logs.

| Method | What the parent does |
|---|---|
| Graduated extinction | Leaves the room. When the child cries, waits some minutes, then goes in for a short check |
| Extinction | Leaves the room, and does not go back in until the morning. Some sources do not recommend it, because many parents find it too hard to do |
| Bedtime fading | Starts with a late bedtime, at which the child falls asleep fast. Then bedtime moves earlier in steps of 15 minutes |
| Parental presence, with each method | Stays in the room. With graduated extinction the parent moves away in 5 steps. With extinction the parent stays for 7 nights |

- **Age limits** (corrected age for a baby born early): not available below 4 months. From 4 to 6 months only
  graduated extinction, after a warning that the parent must confirm. From 6 months graduated extinction and
  extinction. Bedtime fading from 12 months. The 6-month line is the age of the children in the trials; no
  guideline body gives a minimum age.
- **The pace is a scale from 1 (gentle) to 10 (firm).** Graduated extinction: a fixed wait of 2 minutes at 1;
  waits of 2, 4, 6, 8, 10 minutes at 5 (Hiscock 2008); waits of 5, 10, 15 minutes at 10. No source gives a wait
  above 15 minutes, so the scale stops there. Parental presence: 4 nights for each step at 1, 3 nights at 5, 1
  night at 10. Bedtime fading: 15 minutes earlier after 2 good nights; at the firm end after 1 good night, and
  then 30 minutes.
- **The switch for the scale.** On: the parent's answer after each night moves the scale one step for the next
  night ("too hard": gentler; "it can go faster": firmer). Off: the scale stays, and the parent moves it by hand.
- **Changes are for the next night only.** The one risk that the sources document is a parent who goes in after
  long crying outside the plan: this teaches longer crying. So the steps of a night do not change in the night.
- **Tonight and the report.** The page shows the steps for tonight. After each night the parent reports the
  minutes from bed to asleep, the wakes in the night, the minutes of crying (optional), and how the night was
  ("too hard", "all right", "it can go faster"). The parent can pause or end the training at any time.
- **Review.** The goal holds when the child falls asleep in 10 minutes or less with 1 wake or none on 3 nights in
  a row. With no gain after 7 nights, the page says to try a gentler pace or to speak to a child health nurse.
  After 14 nights it says to speak to a nurse or doctor.
- **Pause.** The page asks the parent to pause when a fever or a medicine is logged in the last 24 hours.
- **Feeds at night stay.** The mode does not remove a feed.
- **With the plan.** While the mode runs, the day and night plan takes no step at bedtime. With bedtime fading,
  the night block shows the bedtime of the training.
- **Safety.** Long-term follow-up found no harm (Price 2012, Gradisar 2016). The page says this, and also that
  sleep training is a choice.
- **API**: `GET`, `PUT` and `DELETE /api/v1/children/{id}/sleep/training`, and
  `POST /api/v1/children/{id}/sleep/training/nights` for the report of a night. There is no MCP tool for sleep
  training.

Sources of the numbers: Hiscock 2008, Mindell 2006 (AASM review), Price 2012, Gradisar 2016, Cooney 2018, France
and Hudson 1990. The file is `src/frecklebubby/data/sleep_training.json`; the rules are in
`src/frecklebubby/services/training.py`. No verified numbers exist for these, so the app does not set them: a
night-by-night table of waits, a wait above 15 minutes, and bedtime fading together with parental presence (the
bedtime steps are then the same as with no presence).

## Sleep model

The Home screen shows the next nap or bedtime. With the bundled **sleep norms file** it uses your child's last 14 days and typical patterns of babies of the same
age, and it shows an 80 % range ("earliest" to "latest"). Insights then also show the current nap stage (for example
"Mostly 3 naps a day"), compare total sleep with babies of the same age, and show a card when a nap change is common
at this age. The recommended sleep ranges (AASM 2016, NSF 2015) stay the main reference.

- **What it is**: a JSON file with sleep percentiles by age (0 to 24 months) and the settings of the predictor. It
  has no data about single babies.
- **Where it comes from**: made with `training/sleep/` from the infant-sleep data of Liu et al. (2019),
  "Time-Series Analysis via Low-Rank Matrix Factorization Applied to Infant-Sleep Data"
  (<https://arxiv.org/abs/1904.04780>): 700 babies whose parents logged sleep in the Baby Connect app. On babies
  not used to make the file, the start of the next sleep was within 30 minutes 53 % of the time (old table 49 %);
  the median error was 27 minutes (old table 32 minutes). How to make the file: `training/sleep/README.md`.
- **Own calculation**: the values in the file are this project's own calculation from the logs. The paper of Liu
  et al. does not give them. The "longest sleep at night" of the file is the longest logged sleep. From about 6
  months it is 1 to 2 hours longer than the longest sleep with no waking of the cohort studies, because short
  wakings are often not logged. The day and night plan does not use it.
- **Licence**: the data is open for non-commercial use with attribution to Liu et al. The norms file
  (`src/frecklebubby/data/sleep_norms.json`) and the data file (`training/sleep/data/`) have the same terms.
- **Your own file**: put `sleep_norms.json` in the data folder (`DATA_DIR/sleep_norms.json`; in the container
  `/data`, the `data` volume), or set `SLEEP_NORMS_PATH` to its full path. It replaces the bundled file. Restart is
  not necessary.
- **Fallback**: a table of common wake windows by age (`src/frecklebubby/data/wake_windows.json`). The app uses it
  when the file is missing or not valid, when the child is older than 24 months, or when no night sleep is
  logged in the last 24 hours.

## Voice commands

You can log things and ask questions with your voice. The words go to the assistant, the same as typed words:
"wet nappy", "she had 120 ml of formula", "start a nap", "how long can she stay awake?".

- **Talk button** (microphone, next to "Tell me what happened" on Home and next to the question box in the
  Assistant): tap, say your words, tap again.
- **Hands free** (wave button, next to the microphone): the app listens. Say **"Hey Bubby"** or **"OK Bubby"** and
  then your words. A short sound tells you that the app heard the keyword. You can also say the keyword, wait for
  the sound, and then say your words.
- **Hold-to-talk button on the side** (Settings > Voice): a large see-through button on the left or right side of
  the screen, at the height you select, on all pages. Hold it down, say your words, and let go. It is for use with
  one hand.
- **Read the answer aloud** (Settings > Voice): off, for hands free only, or for all voice commands. The answer
  always shows on the screen too. The voice is the voice of your phone or browser.

**Progress.** After you speak, the voice card shows a moving bar and a line of text while the server changes the
speech into words ("I heard you. Changing speech to words…") and while the assistant works ("Working…"). Your
words show as soon as the server has them ("You said: …").

A voice command **saves the entries immediately**, because you have no hand free to confirm. When the app is not
sure (for example the amount was not in your words), the entry is saved with the text "Not sure: …". You can undo
it in the voice card or in the Assistant, and you can change or delete each entry in the timeline. An exact copy
of another item in the same command is not saved.

**Limits of hands free.** A web app can listen only while the app is open and the screen is on. With hands free on,
the app keeps the screen on, so connect the phone to power for long use. Hands free stops when you lock the phone
or go to another app.

**Privacy.** The speech-to-text model (Whisper) runs on your own server, on the CPU. No audio goes to a third
party. With hands free on, the phone finds each spoken phrase and sends it to your server for the keyword check.
When the phrase does not start with the keyword, the server gives back no text. The server does not store or log
the sound or the text. Read aloud uses the speech voice of the device; some browsers use an online voice.

**Server settings** (`.env`):

- `VOICE=false` removes the voice buttons.
- `WHISPER_MODEL` (default `small.en`, about 500 MB, about 1 second for a command on a modern CPU). The first start
  downloads the model to `DATA_DIR/models/whisper`. `base.en` is faster and makes more errors.
- Other languages: `WHISPER_MODEL=small` and `WHISPER_LANGUAGE=` (empty). The keyword and the assistant are English.
- `LIMIT_VOICE` (default `300/300`): recordings per user in a time window.
- **Without containers**: install the extra (`uv sync --extra voice`).
- **Microphone**: browsers give the microphone only to HTTPS pages (or `localhost`). See [HTTPS](https.md#https).

API: `POST /api/v1/voice/transcribe` (a WAV file: one channel, 16 bit, 16 kHz, 30 seconds maximum; form field
`wake=true` for the keyword check) gives `{"heard", "text"}`. `POST .../assistant/chat` takes `"voice": true`.

## Cry helper

The **Crying?** tile on the Home screen answers "what do I check first?".

- **Just tell me what to check**: uses only the logs (last feed, last sleep, last nappy, age). It ranks the likely
  needs, gives things to try and says when to get medical help. Each fact has a source from the built-in NHS and CDC
  library. This part needs no model and no microphone.
- **Listen**: records 10 seconds and adds a guess from the sound. The audio is analysed on your server and is
  not stored.
- You can save the crying time, the reason and what helped to the timeline. The first reason of the list is
  selected, and you can select another one from the list. You can change it later in the entry. Reports show
  crying per day.

**The sound guess is experimental. It is a guess, not a diagnosis.** There are two models:

- **Cry detector**: finds crying and snoring in the recording. On the test recordings of its dataset it found 40 of
  43 clips with a cry and gave no false alarm on 39 clips without one.
- **Cry reason** (hungry, tired, burping, belly pain, discomfort, scared): trained on 489 clips where the label is
  the parent's own guess, and 382 of them say "hungry". On babies the model had not heard it was right 80 % of the
  time; "always hungry" is right 78 % of the time. Thus the logs decide the order of the list, and the sound guess
  is shown only as a hint. The app reads these numbers from `model_card.json` and shows them to the parent.

The model files are bundled in `src/frecklebubby/data/models/cry/`. They are for **non-commercial use, with
attribution** (ICSD is CC BY-NC-SA 4.0; see `NOTICE.txt` in that folder). Without the files, or without the `cry`
extra, the app says "Sound analysis is not installed on this server." and the rest works.

- **Make the files again**: `training/cry/README.md`. You need the ICSD dataset and the DeepInfant clips.
- **Your own models**: put `cry_detector.onnx`, `cry_reason.onnx`, `model_card.json` and `NOTICE.txt` in
  `DATA_DIR/models/cry` (in the container `/data/models/cry`, the `data` volume), or set `CRY_MODEL_DIR`. They
  replace the bundled models.
- **Without containers**: install the extra (`uv sync --extra cry`) and the `ffmpeg` program. The container image has
  both.
- **Microphone**: browsers give the microphone only to HTTPS pages (or `localhost`). See [HTTPS](https.md#https).

## Knowledge library and licences

The assistant answers from these sources and shows each source it used:

- **Built-in library** (`src/frecklebubby/data/library/`): pages from the NHS and the CDC, and the app's own
  summaries of other sources. Each file gives its licence in the field `licence`, and the app shows that field
  with the source.
  - NHS pages (the main website, `www.nhs.uk`): Contains public sector information licensed under the Open
    Government Licence v3.0. The files are extracts that the app keeps. They are not the current text of the NHS
    website. A file with a changed layout says "Adapted by Frecklebubby". The NHS does not endorse Frecklebubby.
  - NHS Best Start in Life (`www.nhs.uk/best-start-in-life`, before "Start for Life"): all rights reserved. This
    site is not under the Open Government Licence. The library does not copy these pages. The files
    `nhs-best-start-summary` and `toilet-training-ages` give the facts in the app's own words and name the page.
    Only a short extract in quotation marks is the text of a page.
  - CDC pages: Material developed by CDC. Public domain; reference does not imply endorsement by CDC or the U.S.
    Government. Available free at cdc.gov. The CDC does not permit a change to the substance of its text. Thus a
    file with the publisher "CDC" holds extracts of the CDC text. A summary of a CDC page has the publisher "Frecklebubby" and
    says that it is the app's own summary.
  - CDC "Learn the Signs. Act Early." milestone checklists (public domain), with the same notice.
  - The app changed gendered pronouns for the child to they, them and their in the CDC text. It made no other
    change.
  - Own summaries (publisher "Frecklebubby (own summary of ...)"): the facts of studies and of guidance from
    bodies such as NICE, the AAP, the WHO and the AASM, in the app's own words. The text of these sources is not
    copied. Each file names its sources and has a part "Strength of the evidence". Two of these files are
    `feeding-frequency-cluster-growth-spurts` (frequent feeding, cluster feeding and growth spurts) and
    `sleep-by-age-naps-night` (sleep by age, naps and the night from birth to 5 years).
  - USDA WIC pages: the terms are not verified. The library holds no WIC text.
  - A test (`tests/test_library_m13.py`) checks the licence wording of each file.
- **Trusted sources (links only)**: for example Raising Children Network, Red Nose, healthdirect, AAP and
  well-known sleep books. Frecklebubby stores only the title and the link, not their text.
- **WHO growth data** (`src/frecklebubby/data/growth/`): WHO Child Growth Standards, World Health Organization,
  2006. WHO allows use for non-commercial purposes with acknowledgment of WHO as the source. If you use
  Frecklebubby commercially, get written permission from WHO. WHO does not endorse Frecklebubby. See
  `src/frecklebubby/data/growth/NOTICE.md`.
- **Your uploads**: in **Settings > Knowledge sources** you can add PDF, EPUB, text or Markdown files (up to
  50 MB), for example notes from your doctor. Only your family can use them. You can delete them.
- **Web lookup** (off by default): in **Settings > AI model** you can let the assistant read pages from an approved
  list of medical websites. The same page shows the list. Pages are kept for 7 days.

#### Change the approved websites

The person who runs the server sets the list. A user cannot change it in the app. The assistant does not search the
web: it reads only the pages in a fixed list, and only from the approved websites.

1. Add or remove the website in `src/frecklebubby/data/web_allowlist.txt`. Write one host name on each line,
   for example `www.rch.org.au`. Do not write `https://` or a path. `example.org` and `www.example.org` are two
   different hosts.
2. Add or remove the pages in `src/frecklebubby/data/sources.yaml`. Each page is one item with `kind: web`:

   ```yaml
   - id: rch-fever
     title: Fever in children
     publisher: The Royal Children's Hospital Melbourne
     year: 2025
     url: https://www.rch.org.au/kidsinfo/fact_sheets/Fever_in_children/
     kind: web
     topics:
     - fever
     summary: One or two sentences that say what the page tells a parent.
   ```

   The `id` must be new. The `url` must start with `https://` and its host must be in `web_allowlist.txt`.
   The assistant selects a page when the question shares words with its `topics`, `title` or `summary`.
3. Build the app again and restart it: `docker compose build app && docker compose up -d`.

Add only websites you trust for medical facts, such as a health department or a children's hospital. The assistant
gives the text of these pages to parents as a source.

If a question is not covered by the sources, the assistant says so. It then lists up to three trusted pages on the
topic as links. This list comes from the source list by fixed rules, not from the model. Urgent warnings (for
example a fever in a baby under 3 months) come from fixed rules, not from the model, and always show first.
