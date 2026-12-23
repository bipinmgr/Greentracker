# Green Tracker leave management: usage examples

All times are Nepal time. The names and IDs below are examples. The Operation Manager is shown as @Manager. LEAVE_MANAGER_ROLE_ID can be that person's user ID or an Operation Manager role ID.

Channels used:
- `#🏖️-leave`: the dedicated leave channel (`LEAVE_CHANNEL_ID`), where employees ask for leave.
- `#🔒-leave-review`: the private review channel (`LEAVE_REVIEW_CHANNEL_ID`), visible only to the Operation Manager and GreenTracker.
- `#🐸-daily-log`: the clock-in/clock-out log (`LOG_CHANNEL_ID`), which Josh reads.

---

## Example 1: An employee requests sick leave

1. Anny opens `#🏖️-leave` and types `/leave`, or clicks the **📝 Request leave** button.

2. GreenTracker replies privately (only Anny sees it):

```
Choose the type of leave. Only you can see this.
[ Choose leave type            ▾ ]
   🚨 Emergency   Urgent: shown first to the Operation Manager
   🤒 Sick
   🗓️ Personal
```

3. Anny picks **Sick**. A private form opens:

```
Sick leave request
Start date *                          [ 2026-12-28 ]
End date (same as start for one day) * [ 2026-12-28 ]
Reason *                              [ Fever, will rest and see a doctor ]
                                   [Cancel] [Submit]
```

4. After Submit, Anny sees privately:

```
Your sick leave request #1 (Mon, 28 Dec 2026 (1 working day)) was sent to the Operation Manager for approval. You will get a DM when it is decided.
```

5. In `#🔒-leave-review`, the Operation Manager sees this card:

```
📝 Leave Request #1
@Anny (Anny)
Type: Sick                 Status: ⏳ Pending approval
Dates: Mon, 28 Dec 2026 (1 working day)
Reason: Fever, will rest and see a doctor
Requested: 23 Dec 2026, 07:20:10 PM
Green Mails Leave • Nepal time
[ Approve ] [ Deny ]
```

Nothing is recorded as leave yet. The request stays pending until the Operation Manager decides.

If a date is wrong, Anny gets a private message such as `The end date cannot be before the start date.` or `Use dates like 2026-12-24 (YYYY-MM-DD) or 24-12-2026.` and can run `/leave` again. If Anny already has a pending or approved request for those dates, the bot replies `You already have a pending leave request (#1) covering those dates.`

---

## Example 2: An employee requests personal leave across several days and checks its status

1. Sadika clicks **📝 Request leave** in `#🏖️-leave`, picks **Personal**, and fills in the form:

```
Personal leave request
Start date *                          [ 25-12-2026 ]
End date (same as start for one day) * [ 27-12-2026 ]
Reason *                              [ Family event out of town ]
```

Dates can be typed as `DD-MM-YYYY` or `YYYY-MM-DD`.

2. Sadika sees privately:

```
Your personal leave request #2 (Fri, 25 Dec 2026 to Sun, 27 Dec 2026 (2 working days)) was sent to the Operation Manager for approval. You will get a DM when it is decided.
```

Saturday 26 Dec is the team holiday, so it is not counted as a leave day. The request covers 2 working days.

3. Later Sadika types `/myleaves` in any channel and sees privately:

```
Your leave requests
⏳ #2 Personal · Fri, 25 Dec 2026 to Sun, 27 Dec 2026 (2 working days) · pending
```

4. After the Operation Manager approves it, `/myleaves` shows:

```
Your leave requests
✅ #2 Personal · Fri, 25 Dec 2026 to Sun, 27 Dec 2026 (2 working days) · approved
```

---

## Example 3: The Operation Manager reviews an urgent emergency leave, decides, and checks the queue and history

### 3a. The employee asks for emergency leave

Bipin types `/leave` in `#🏖️-leave`, picks **🚨 Emergency**, and submits:

```
Emergency leave request
Start date *                          [ 2026-12-24 ]
End date (same as start for one day) * [ 2026-12-24 ]
Reason *                              [ Family emergency, hospital visit ]
```

Bipin sees privately:

```
Your emergency leave request #3 (Thu, 24 Dec 2026 (1 working day)) was sent to the Operation Manager for approval. You will get a DM when it is decided.
```

### 3b. The manager sees the urgent card in the private review channel

In `#🔒-leave-review`, GreenTracker posts the emergency card in red with an urgent flag:

```
🚨 URGENT · Emergency Leave Request #3
@Bipin (Bipin)
Type: Emergency · 🚨 Urgent    Status: ⏳ Pending approval
Dates: Thu, 24 Dec 2026 (1 working day)
Reason: Family emergency, hospital visit
Requested: 23 Dec 2026, 07:31:42 PM
Green Mails Leave • Nepal time
[ Approve ] [ Deny ]
```

### 3c. Emergency requests go to the top of the manager's queue

Discord always shows messages from oldest to newest, so the emergency card appears below the older cards. To put emergencies first, GreenTracker keeps one pinned **📋 Pending leave requests** message in `#🔒-leave-review`. It lists pending emergency requests first and the other pending requests oldest first. It updates every time a request is submitted, approved or denied.

Pinned message in `#🔒-leave-review`:

```
📋 Pending leave requests (🚨 emergency first, then oldest first)
1. 🚨 #3 Bipin · Emergency · Thu, 24 Dec 2026 (1 working day) · requested 23 Dec 2026, 07:31:42 PM
2. #1 Anny · Sick · Mon, 28 Dec 2026 (1 working day) · requested 23 Dec 2026, 07:20:10 PM
3. #2 Sadika · Personal · Fri, 25 Dec 2026 to Sun, 27 Dec 2026 (2 working days) · requested 23 Dec 2026, 07:25:03 PM
```

The manager can also type `/leavequeue` in the review channel to get the same list privately:

```
Manager: /leavequeue
GreenTracker (only the manager sees this):
📋 Pending leave requests (🚨 emergency first, then oldest first)
1. 🚨 #3 Bipin · Emergency · Thu, 24 Dec 2026 (1 working day) · requested 23 Dec 2026, 07:31:42 PM
2. #1 Anny · Sick · Mon, 28 Dec 2026 (1 working day) · requested 23 Dec 2026, 07:20:10 PM
3. #2 Sadika · Personal · Fri, 25 Dec 2026 to Sun, 27 Dec 2026 (2 working days) · requested 23 Dec 2026, 07:25:03 PM
```

If someone who is not the Operation Manager runs `/leavequeue`, they see `Only the Operation Manager can view the leave queue.`

### 3d. The manager approves the emergency leave

The manager clicks **Approve** on card #3. GreenTracker replies privately to the manager:

```
Leave request #3 approved.
```

The card in `#🔒-leave-review` changes to:

```
✅ Leave Approved #3
@Bipin (Bipin)
Type: Emergency · 🚨 Urgent    Status: ✅ Approved
Dates: Thu, 24 Dec 2026 (1 working day)
Reason: Family emergency, hospital visit
Requested: 23 Dec 2026, 07:31:42 PM
Decided by: @Manager · 23 Dec 2026, 07:35:18 PM
Green Mails Leave • Nepal time
[ Approve ] [ Deny ]   (both greyed out)
```

The approved leave is saved in Green Tracker (table `leave_days`: Bipin, 2026-12-24, emergency), and GreenTracker posts this card in `#🐸-daily-log`, where Josh reads the clock-in and clock-out cards:

```
🏖️ Leave Approved
@Bipin is on approved emergency leave.
Start date: Thu, 24 Dec 2026
End date: Thu, 24 Dec 2026
Leave days: 1
Type: Emergency
Approved by: @Manager
Request: #3
Green Mails Attendance • Nepal time
```

The pinned queue drops #3:

```
📋 Pending leave requests (🚨 emergency first, then oldest first)
1. #1 Anny · Sick · Mon, 28 Dec 2026 (1 working day) · requested 23 Dec 2026, 07:20:10 PM
2. #2 Sadika · Personal · Fri, 25 Dec 2026 to Sun, 27 Dec 2026 (2 working days) · requested 23 Dec 2026, 07:25:03 PM
```

### 3e. The employee is notified

Bipin gets a direct message from GreenTracker:

```
✅ Your emergency leave request #3 (Thu, 24 Dec 2026) was approved by the Operation Manager. It is now recorded in Green Tracker.
```

If the employee has DMs closed, the manager's private reply says `Leave request #3 approved. I could not DM the employee; please tell them directly.`

### 3f. The manager denies a request

The manager clicks **Deny** on Anny's card #1. A form opens for the manager:

```
Deny leave request #1
Reason for denial (optional)   [ Please plan sick leave in advance when possible ]
                            [Cancel] [Submit]
```

After Submit, The manager sees privately `Leave request #1 denied.` The card shows `❌ Leave Denied #1`, the status `❌ Denied`, and the manager note. The denied request is removed from the pending queue. It is **not** saved as leave and **not** posted in `#🐸-daily-log`.

Anny gets a direct message:

```
❌ Your sick leave request #1 (Mon, 28 Dec 2026) was denied by the Operation Manager.
Manager note: Please plan sick leave in advance when possible
```

If anyone other than the Operation Manager clicks Approve or Deny, they see `Only the Operation Manager can approve or deny leave.` and nothing changes. If a request was already decided, a second click replies `Leave request #3 was already approved.`

### 3g. Manager-side commands

Pending queue, emergency first:

```
Manager: /leavequeue
GreenTracker (only the manager sees this):
📋 Pending leave requests (🚨 emergency first, then oldest first)
1. #2 Sadika · Personal · Fri, 25 Dec 2026 to Sun, 27 Dec 2026 (2 working days) · requested 23 Dec 2026, 07:25:03 PM
```

Leave history of approved and denied requests, newest decision first:

```
Manager: /leavehistory
GreenTracker (only the manager sees this):
Leave history
❌ #1 Anny · Sick · Mon, 28 Dec 2026 (1 working day) · denied 23 Dec 2026, 07:40:02 PM · note: Please plan sick leave in advance when possible
✅ #3 Bipin · Emergency · Thu, 24 Dec 2026 (1 working day) · approved 23 Dec 2026, 07:35:18 PM
```

History for one employee, or only approved or only denied:

```
Manager: /leavehistory member:@Bipin
GreenTracker (only the manager sees this):
Leave history · Bipin
✅ #3 Bipin · Emergency · Thu, 24 Dec 2026 (1 working day) · approved 23 Dec 2026, 07:35:18 PM

Manager: /leavehistory status:Denied
GreenTracker (only the manager sees this):
Leave history · denied
❌ #1 Anny · Sick · Mon, 28 Dec 2026 (1 working day) · denied 23 Dec 2026, 07:40:02 PM · note: Please plan sick leave in advance when possible
```

Approved leave days as a CSV file:

```
Manager: /leaveexport period:Month
GreenTracker (only the manager sees this): leave-month.csv
User ID,Employee,Leave date,Leave type
839714904428249118,Bipin,2026-12-24,Emergency
```

Each line of the attendance summary shows logged hours, expected hours and approved leave for the period. Expected hours = daily target (3h, or 1.5h for Anny) x working days, with Saturdays and approved leave days left out. Pending and denied leave is not counted.

```
Admin: /attendance period:Month
Month attendance (Nepal time)
Anny: 12h 05m / 34h 30m expected (23 working days)
Bipin: 40h 10m / 66h 00m expected (22 working days) · 🏖️ leave 1 day: 2026-12-24 (Emergency)
...
```

Setup command (admin, run once): `/leavepanel` posts the **📝 Request leave** button in `#🏖️-leave`.
