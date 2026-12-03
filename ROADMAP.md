# Roadmap

This file lists the work that is planned, and the state of work that is in progress. The order is the planned order.
Released work is in [CHANGELOG.md](CHANGELOG.md).

State on 3 December 2026:

| Item | State |
|---|---|
| 1. Localisation, first language: Simplified Chinese | Not started. Two decisions are open. |
| 2. Cry recordings as a labelled dataset | The app part is released (0.9.0). The plug-in runs on the server of the owner. The training pipeline is not started. |
| 3. Tablet Mode: a wide layout for large screens | Complete. Released in 0.10.0. The dashboard view is an idea for later, with no date. |
| 4. Local sign-in: accounts on your own server | Not started. Added on 3 December 2026. |
| 5. A mode with no AI: a small install | Not started. Added on 3 December 2026. |
| 6. Home Assistant | Not started. Added on 3 December 2026. |

## 1. Localisation, first language: Simplified Chinese

The app text, the assistant and the voice commands in more than one language. Simplified Chinese is first.

Findings of a test on 22 November 2026 (six spoken commands from a synthetic Mandarin voice):

- The voice model of today, `small.en`, is English only. It cannot write Chinese.
- The multilingual model `small` writes Chinese in about 1 second for a command, and English stays correct.
  It has the same size (about 500 MB).
- The keyword "Hey Bubby" inside Chinese speech was not recognised. Chinese needs its own keyword.
- The model writes traditional characters unless the prompt is in simplified characters. A conversion step
  after the model makes the result certain.
- Some words came out as other words with the same sound. The larger model made nearly the same errors, so
  the test voice is a likely cause.

To do:

- Change the default voice model to `small`. Send the language of the user with each recording, with a prompt
  and a keyword for each language.
- Tell the read-aloud voice of the device which language to use.
- Test the assistant model in Chinese (logging from plain words, answers with sources).
- Translate the app text. Decide what to do with the knowledge library, which is in English.

Open decisions:

- The Chinese keyword. It must be words that a parent does not say to the child.
- A test with 5 to 10 commands from a real Mandarin speaker, before the build.

## 2. Cry recordings as a labelled dataset for model training

Keep the recordings of the cry helper, with their labels, so that they can be added to the existing training
data (ICSD and DeepInfant) and the sound models can be trained again.

### Done

- **In this repository (released in 0.9.0):** a general extension point for plug-ins (`src/frecklebubby/plugins.py`,
  see [Development](docs/development.md#plug-ins)), the limit of 10 seconds for a recording, and a test that the app
  with no plug-in keeps no audio.
- **In the closed repository:** the plug-in. It runs on the server of the owner (my.frecklebubby.app) since
  23 November 2026, in a private image: the open image of the release, plus the plug-in. It was tested there with a
  real recording: the message, the save, the label and the delete.

What the plug-in does:

- It holds a recording in memory for 10 minutes after the analysis. It writes the clip to the disk only when the
  parent saves the crying entry from the cry helper. A crying entry that is typed in gets no clip.
- It stores one lossless file for each entry, with the label: the reason that the parent selected (as it is), if
  the parent changed the default reason, what helped, the guesses of the helper and of the sound model, the seconds
  of crying that the detector found, the age in days, and the time since the last feed and the last sleep. The label
  has no name and no date of birth.
- It keeps a clip also when the detector finds no crying, because the detector can miss a real cry.
- It deletes the clip when its entry, its child or its family is deleted.
- The owner of each family gets a message one time. A checkbox in **Settings > Options of this server** is on by
  default. After an opt out, no new clip is kept, and the clips from before stay. A carer gets no message.
- The operator can export all clips and one table of labels as a zip file.
- The [privacy policy](https://frecklebubby.app/privacy.html#cry) of the hosted server tells the parent what is
  kept, for what purpose, who can get it, for how long and how to turn it off.

### To build (in the closed repository): the training and publishing pipeline

It runs by hand on the machine of the owner, not as a service. It needs real clips first.

- Read the export of the plug-in in the training kit (`training/cry`). Map the reasons of the parent to the classes
  of the model: the helper has 10 reasons, the model has 6 classes, and "wind" can be burping or belly pain.
- Train with each child as one group, so that a child is not in the training data and the test data at the same
  time. Give more weight to a label that the parent changed from the default: a model must not learn its own guesses.
- Use the seconds of crying in the label to filter the clips where the detector found no crying.
- Ignore the time since the last feed or sleep when it is not plausible. A family can log feeds and sleep in a
  different app.
- Look at the free text "what helped" before it is published, because it can contain a name.
- Publish the dataset with restricted access (a gated dataset on Hugging Face): a person requests access, and the
  owner gives or refuses permission. It contains only the new clips. The other datasets are named as sources.
- At each update of the dataset, remove the clips that were deleted on the server.
- The trained model can be published and included in the open source app.

### Decided

- **The open source app does not keep or send recordings.** The code that keeps the clips, and the training
  pipeline, are in a closed repository. Only the server of the owner uses it. The reason: another person who hosts
  the app must not get a ready tool to collect recordings, because that person can treat the data with less care.
- **The value is in the dataset and the trained model, not in the recorder.** A closed repository does not stop
  another person who writes a recorder. This is accepted.
- **The licence of the app (AGPL-3.0) helps here.** The owner has the copyright and can run a closed plug-in.
  Another person who hosts a changed app for other people must publish the changes.
- **The new clips go on top of the existing dataset.** They do not replace it.
- **A plug-in in the same image, not a second network service.** Then a recording does not go across a network
  before the export, and there is no second sign-in to protect.

### Open decisions

- **The licence of the model.** A fact for that decision: ICSD is CC BY-NC-SA 4.0, so a model that is trained with
  it is limited to non-commercial use.

## 3. Tablet Mode: a wide layout for large screens

The app is one column of 520 px on all screens today. On a tablet in landscape, a laptop or a desktop computer,
most of the screen is empty. Tablet Mode uses that room to show more information at one time.

Decided:

- **Two uses, in two steps.** Step 1 is the wide layout for normal use: the same tasks as on the phone, with more
  in view. Step 2 is a dashboard view for a tablet that stands in the nursery or the kitchen and is always on.
- **Automatic by the width of the window, with a setting to turn it off.** A window that is wide enough gets the
  wide layout. A phone, and a tablet in portrait, keep the layout of today. A person can force the phone layout in
  **Settings > Appearance**.
- **The bottom bar stays.** The navigation is the same in each mode, so that the app is familiar. There is no side
  bar.
- **The Home screen shows panels next to the tiles and the timers.** The panels are:
  - the timeline of today,
  - the day and night plan,
  - the insights and the week pattern,
  - the assistant.
- **The user selects the panels.** Each panel can be shown or hidden.
- **The panel selection is kept for each device.** A phone and a tablet of the same person can have different
  values.
- **The assistant panel on Home is the full chat.** A wide screen has the room. A person who does not want it
  can hide the panel.
- **The dashboard view only shows data.** It cannot log entries. A tablet on a wall is signed in as one carer, and
  a person logs entries on their own device, with their own name.
- **Each other screen gets a wide layout too:** History, Reports, the assistant, Notifications and Settings. For
  example, History shows the week and the selected day side by side.

Task list, step 1 (the wide layout). Released in 0.10.0.

- [x] 1. **The mode switch.** One state `wide` from the width of the window (start value: 960 px, so that an iPad
  in portrait keeps the phone layout). A setting in **Settings > Appearance** forces the phone layout. The value
  is kept on the device.
- [x] 2. **The frame.** In wide mode, the header and the content use the width of the window, to a maximum. The
  bottom bar stays and its tabs stay in the centre. Sheets get a maximum width.
- [x] 3. **Panels as components.** The chat, the insights and the day and night plan are part of the assistant
  screen today. Move each to its own component, with no change to the assistant screen.
- [x] 4. **Home.** Left column: the timers, the next sleep, the "What happened?" field and the tiles. The other
  room: the panels Today, Day and night plan, Insights with the week pattern, and Assistant (the full chat). The
  chat on Home and the chat on the assistant screen show the same conversation.
- [x] 5. **The panel selection and order.** The panels button in the header starts an edit mode. There, each
  panel can be hidden or shown, and moved with a drag or the arrow keys. The selection and the order are kept on the device.
- [x] 6. **History.** The week pattern and the selected day side by side.
- [x] 7. **Reports.** The charts in two columns. The growth chart uses the full width.
- [x] 8. **Assistant.** The chat and the selected tab (Insights, Sleep plan or Milestones) side by side.
- [x] 9. **Notifications and Settings.** Lists in two columns where that helps. Forms keep a width that is easy to
  read.
- [x] 10. **Access.** Touch targets, keyboard use and the order for a screen reader stay correct. The order in
  the page source is the order of the phone layout.
- [x] 11. **Tests.** Playwright at a tablet size (1180 × 820) and a desktop size (1440 × 900). One test that an
  iPad in portrait (820 × 1180) keeps the phone layout. One test of the setting that forces the phone layout.
  The present tests at the phone size must pass with no change.
- [x] 12. **Docs.** New screenshots, a page in `docs/`, the README, the landing page and the changelog.
- [x] 13. **Release 0.10.0.** The full release procedure, with the private image and the live check.

Tablet Mode is complete. The wide layout is in use on the server of the owner.

An idea for later, with no date (the dashboard view, step 2 in the list above):

- A view with large text that a person can read from a distance: the timers that run, the time since the last
  feed, nappy and sleep, and the next sleep of the plan.
- The screen stays on (the Screen Wake Lock function of the browser), and the data updates with no touch.
- A dark variant for the night, so that the screen does not light the room.

## 4. Local sign-in: accounts on your own server

Today a server has two sign-in modes. `AUTH_MODE=clerk` needs an account with Clerk, an external service.
`AUTH_MODE=dev` has no sign-in and is only for tests. A person who hosts the app at home has no good option:
the data stays on the server, but the sign-in does not.

To do:

- A third mode, `AUTH_MODE=local`. The server keeps the accounts: an email address or a name, and a password.
- The first person who opens a new server makes the owner account. After that, a person joins only by invite,
  as today.
- Passwords are stored as a hash with a slow function (argon2id). A limit on wrong passwords, like the limit on
  bad tokens of today.
- A session that stays signed in on a device, and a sign-out of all devices.
- A way to set a new password without email: a command on the server makes a link for one use.
- The MCP server and the REST API work in this mode (tokens for each user, as today).
- Docs: `docs/sign-in.md`, `.env.example` and the quick start. Tests for each of the points above.

Open decisions:

- **The default for a new install.** `local` makes the quick start short and needs no external account. The hosted
  server stays on `clerk`.
- **A move between modes.** If a server can change from `clerk` to `local` and keep its users, or not.
- **Passkeys.** In the first release or later.

## 5. A mode with no AI: a small install

The install of today starts a model server and downloads a model of about 5 GB. The app works when the model
is not there, but the screens still show the assistant, and the compose file always starts the model server.
A person with a small computer (for example a Raspberry Pi) wants only the tracker.

To do:

- One setting, `AI=false`. The model server is not started and no model is downloaded.
- With this setting the app hides the parts that need a model: the chat, the "What happened?" field for plain
  words, the voice commands and the insights that the model writes.
- The parts that use no model stay: all tracking, timers, history, reports, reminders, the import, and the day and
  night plan (it is calculated, not written by a model). The sleep plan in words is hidden.
- The cry helper: find out which parts need the language model and which only need the sound model.
- A small compose file, or a compose profile for the model server, so that the quick start has one command for
  each of the two installs.
- Measure the memory and the disk space of the small install and write the numbers in the README.
- A test that the app with `AI=false` makes no request to a model server.

Open decisions:

- **Voice without the assistant.** Voice commands need the speech model (about 500 MB) and the language model.
  A possible later step: speech to text for notes only.

## 6. Home Assistant

Many people who host their own apps use Home Assistant. They want the data of the baby on their dashboards and
in their automations: a light that goes on at the next feed, a button next to the changing table that logs a nappy.

To do:

- A custom integration, installed through HACS. It uses the REST API with a token of one user.
- Sensors for each child: the time and the details of the last feed, sleep, nappy and each other type, the timers
  that run, the totals of today, and the next sleep of the plan.
- Services to log an entry and to start or stop a timer. Then a button, a voice assistant or an automation can
  log.
- Events for a new entry and for a seat warning, so that an automation can start from them.
- Find out what the REST API lacks for this (for example one request that gives the state of all types) and add
  it to the app.
- Docs with example dashboards and automations.

Open decisions:

- **Where the integration lives.** A second repository is usual for HACS.
- **An add-on.** An add-on installs the app from inside Home Assistant OS. It depends on item 5, because most of
  those computers are small. It is a later step.
- **The order of items 4, 5 and 6.** Recommended: 4, then 5, then 6. Each item makes the next more useful.
