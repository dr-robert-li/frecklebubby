# Operations

This guide tells you how to move your data from Huckleberry and how to make a backup.

## Move from Huckleberry

**Settings > Import from Huckleberry** copies your children and their full history (sleep, feeds, nappies, potty,
pumping, growth, temperature, medicine, activities) from your Huckleberry account.

- Enter your Huckleberry email and password, and sign in. The password is used only during the import. It is
  not stored or logged.
- The page shows the children of the Huckleberry account. For each one, select where the data goes: a new child,
  a child you have now, or no copy. A child you have now keeps its name and birth date.
- The import runs in the background and shows its progress. You can leave the page.
- You can run it again at any time. It does not make copies twice. A new run updates the entries that it imported
  before.
- Entries that you made in Frecklebubby are never changed. This is also true for an imported entry after you edit
  it here, and an imported entry that you delete here does not come back.
- Rows that are not valid (for example a time in the future or a bottle over 500 ml) are skipped. The result
  lists them.
- Huckleberry is never changed.

### Keep in sync

You can use the two apps together for some time. Set **Keep in sync** for a child when you start the import.

- The server then reads Huckleberry again on a schedule: each 1 to 24 hours, as you select.
- Each sync reads the look-back time again: 24 hours to 7 days, as you select. New and changed Huckleberry
  entries come to Frecklebubby. An entry that you delete in Huckleberry in that time is also deleted here, but
  only if it came from Huckleberry and you did not edit it here.
- The sync goes one way. Nothing goes to Huckleberry.
- The server stores a sign-in token for Huckleberry, not your password. The token is encrypted with a key that
  only your family has. The key is a file in the data folder, in `keys/huckleberry/`. The server makes it when
  you turn sync on. An admin does not need to do anything.
- The encryption protects the token in a copy of the database. It cannot protect the token from a person who
  controls the server.
- An admin can set `SYNC_KEY` in `.env`. Then that one key is used for all families and there are no key files.
- If Huckleberry refuses the sign-in, the sync stops and you get a notification. Sign in again on the import
  page to start it again.
- **Turn off sync** deletes the token and the key of your family. Your entries stay.
- Huckleberry gives no official support for this access. They can change or block it at any time. Then the sync
  stops, and your data in the two apps stays safe.

### Entries to review

A Huckleberry entry is not copied when it clashes with an entry here:

- The same event is in the two apps: same child, same type, and start times not more than 5 minutes apart.
- Huckleberry changed an entry after you edited it here.

The import page lists these pairs. For each pair, select **Keep mine**, **Use Huckleberry** or **Keep both**.
The import shows the number of pairs in its result. The sync sends a notification, at most one each day.

The import page also has a list **Huckleberry entries left out**. It shows the entries that stay out because you
selected "Keep mine", or because you deleted the imported entry here. **Bring back** puts an entry back.

> The import was used with a real Huckleberry account. Keep in sync is tested with a built-in fake account.

This project is not affiliated with Huckleberry Labs Inc.

## Backup

All data is in one SQLite database in the data folder (`/data` in the container, the volume `data`). The same folder
has the key for push notifications (`vapid_private.pem`) and the keys of keep in sync (`keys/`). Keep them together.
Without the keys of keep in sync, each user signs in to Huckleberry again.

```bash
# copy the database out of the running container (safe while it runs)
docker compose exec app python -c "import sqlite3; sqlite3.connect('/data/frecklebubby.db').backup(sqlite3.connect('/data/backup.db'))"
docker compose cp app:/data/backup.db ./frecklebubby-backup.db
# podman compose has no "cp": use the container name from "podman ps", for example
podman cp frecklebubby_app_1:/data/backup.db ./frecklebubby-backup.db
```

To restore: stop the app, copy the file back to `/data/frecklebubby.db`, delete `frecklebubby.db-wal` and
`frecklebubby.db-shm` if they are in the folder (they belong to the old database), and start the app. You can also copy the whole
volume with your normal volume backup tool. You can also export a CSV for each child in **Reports**.
