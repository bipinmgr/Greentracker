# Green Mails Attendance
Python 3.11+; copy .env.example to .env and fill token and guild ID. Install requirements and run python bot.py. Invite bot with bot and applications.commands scopes; give View Channels, Send Messages, Attach Files, Read Message History. Voice state intent is not privileged. Assign employees with /assign. /hours is personal; /attendance, /export, /unassign are management-only. Reports use Nepal calendar days, Monday-start weeks and calendar months. Only assigned voice channel counts. Mute does not stop tracking. No audio collected. Reports clip sessions to report period and use last verified presence (up to 30 seconds behind). Outages are excluded conservatively, so review missing time manually. No historical import or correction command in this starter. Deploy a single replica on Railway with persistent volume /data and DB_PATH=/data/attendance.db; set token and guild ID as private service variables. Do not upload .env or database. Keep backups of database and exports. Test joins, moves, disconnects and restarts before payroll use.

## Clock-in/clock-out log
Set LOG_CHANNEL_ID to the 🐸-daily-log channel (1417191373765087352). The bot posts 🟢 Clocked In and 🔴 Clocked Out embeds there when an assigned employee joins or leaves their voice channel.

## Leave management
Leave requests are stored in the same SQLite database (tables leaves, leave_days, settings), so keep DB_PATH on the Railway volume.

Environment variables (same style as the existing ones):
- LOG_CHANNEL_ID: 🐸-daily-log, where approved leave is also posted as a 🏖️ Leave Approved card.
- LEAVE_CHANNEL_ID: the dedicated leave channel where employees use /leave or the Request leave button.
- LEAVE_REVIEW_CHANNEL_ID: a private channel that only the Operation Manager and the bot can view. Leave cards with Approve and Deny buttons are posted here.
- LEAVE_MANAGER_ROLE_ID: the Operation Manager's role ID, or that person's own user ID. Only that role or that person can approve, deny, or use /leavequeue, /leavehistory and /leaveexport. For Sunsil, use Sunsil's user ID 927474366319579177.

If any leave variable is missing, /leave replies that leave requests are not set up, and clock-in/clock-out keeps working as before.

Discord setup:
1. Decide who the Operation Manager is. Use that person's user ID, or a role ID if several people should approve. No separate role is needed when you use a user ID.
2. Create the leave channel, for example #🏖️-leave, where employees can view and send messages.
3. Create a private review channel, for example #🔒-leave-review. Deny View Channel for @everyone, then allow View Channel, Send Messages, Read Message History and Embed Links for the Operation Manager and for GreenTracker. Members with Administrator permission can still see private channels.
4. Make sure GreenTracker can send DMs to employees (shared server is enough; employees must allow DMs from server members).
5. Add the IDs as Railway variables and redeploy. Enable Developer Mode in Discord, then right-click a channel, role or member and choose Copy ID.
6. An admin runs /leavepanel once to post the Request leave button in the leave channel.

Flow:
- /leave (or the Request leave button) replies privately with a type picker: Emergency, Sick, Personal. The chosen type opens a private form for start date, end date and reason. Dates accept YYYY-MM-DD or DD-MM-YYYY.
- The request is saved as pending and posted to the review channel. Emergency requests get a red 🚨 URGENT card.
- Discord shows messages in the order they were posted, so the bot also keeps a pinned 📋 Pending leave requests message in the review channel. It lists pending emergency requests first, then the others oldest first, and updates whenever a request is submitted or decided. /leavequeue shows the same list privately.
- Nothing is auto-approved. Only the Operation Manager can press Approve or Deny. Deny opens an optional note that is sent to the employee. A request can be decided only once.
- The buttons use fixed IDs (discord.py dynamic items), so they keep working after a bot restart.
- On approval the leave dates are written to leave_days (Saturdays are skipped because Saturday is the team holiday), a 🏖️ Leave Approved card is posted in 🐸-daily-log for Josh, the review card is updated, and the employee gets a DM. Pending and denied requests are never written to leave_days or posted in 🐸-daily-log. If the bot was offline when the daily-log card should have been sent, it sends it on the next start.
- On denial the employee gets a DM with the manager note, if one was given.
- /attendance adds an Approved leave section for the chosen period.

Commands:
- /leave: request leave (leave channel only, private reply).
- /myleaves: your own leave requests and their status.
- /leavepanel: admin posts the Request leave button.
- /leavequeue: Operation Manager, pending requests with emergency first.
- /leavehistory [member] [status]: Operation Manager, approved and denied requests, newest decision first.
- /leaveexport [period]: Operation Manager, CSV of approved leave days.

See USAGE.md for examples.

Offline check (does not connect to Discord): python tests/test_leave_offline.py
