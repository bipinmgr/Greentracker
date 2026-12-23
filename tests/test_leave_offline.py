"""Offline check of the Green Tracker leave logic. Never connects to Discord.
Run from the project folder: python tests/test_leave_offline.py"""
import os, sys, asyncio, tempfile, importlib.util
from datetime import date
from types import SimpleNamespace

TMP=tempfile.mkdtemp()
os.environ.update(DISCORD_TOKEN='offline-test', DISCORD_GUILD_ID='1', DB_PATH=os.path.join(TMP,'attendance.db'),
    LOG_CHANNEL_ID='100', LEAVE_CHANNEL_ID='200', LEAVE_REVIEW_CHANNEL_ID='300', LEAVE_MANAGER_ROLE_ID='400')
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec=importlib.util.spec_from_file_location('bot', os.path.join(ROOT,'bot.py')); bot=importlib.util.module_from_spec(spec); spec.loader.exec_module(bot)
import discord

MANAGER, EMPLOYEE, OTHER = 10, 21, 22
sent=[]  # (channel_id, embed title or content, view)
edits=[]
dms={}

class FakeMsg:
    _n=1000
    def __init__(self, ch): FakeMsg._n+=1; self.id=FakeMsg._n; self.ch=ch
    async def edit(self, **kw): edits.append((self.ch.id, self.id, kw))
    async def pin(self): pass
class FakeChannel(discord.TextChannel):
    def __init__(self, cid): self.id=cid
    async def send(self, content=None, embed=None, view=None, **kw):
        sent.append((self.id, embed.title if embed else content, view)); return FakeMsg(self)
    def get_partial_message(self, mid):
        m=FakeMsg.__new__(FakeMsg); m.id=mid; m.ch=self; return m
class FakeGuild:
    def get_channel(self, cid): return FakeChannel(cid) if cid in (100,200,300) else None
class FakeUser:
    def __init__(self, uid, dm_ok=True): self.id=uid; self.dm_ok=dm_ok
    async def send(self, content): 
        if not self.dm_ok: raise discord.HTTPException(SimpleNamespace(status=403, reason='Forbidden'), 'Cannot send messages to this user')
        dms.setdefault(self.id, []).append(content)
class FakeResponse:
    def __init__(self): self.done=False; self.replies=[]; self.modal=None
    def is_done(self): return self.done
    async def send_message(self, content=None, **kw): self.done=True; self.replies.append((content, kw))
    async def defer(self, **kw): self.done=True
    async def send_modal(self, modal): self.done=True; self.modal=modal
class FakeFollowup:
    def __init__(self, resp): self.resp=resp
    async def send(self, content=None, **kw): self.resp.replies.append((content, kw))
class FakeInteraction:
    def __init__(self, user_id, roles=(), channel_id=300, guild=None):
        self.user=SimpleNamespace(id=user_id, display_name={MANAGER:'Sunsil',EMPLOYEE:'Anny',OTHER:'Sadika'}.get(user_id,'User'), roles=[SimpleNamespace(id=r) for r in roles])
        self.guild=guild or GUILD; self.channel_id=channel_id; self.response=FakeResponse(); self.followup=FakeFollowup(self.response)

GUILD=FakeGuild()
USERS={EMPLOYEE:FakeUser(EMPLOYEE), OTHER:FakeUser(OTHER, dm_ok=False), MANAGER:FakeUser(MANAGER)}
bot.bot.get_guild=lambda gid: GUILD
bot.bot.get_user=lambda uid: USERS.get(uid)

results=[]
def check(name, cond):
    results.append((name, bool(cond))); print(('PASS ' if cond else 'FAIL ')+name)

def review_cards(): return [s for s in sent if s[0]==300 and s[2] is not None]
def log_cards(): return [s for s in sent if s[0]==100]

async def main():
    # Date parsing and validation
    check('parse YYYY-MM-DD', bot.parse_date('2026-12-24')==date(2026,12,24))
    check('parse DD-MM-YYYY', bot.parse_date('24/12/2026')==date(2026,12,24))
    check('bad date rejected', bot.validate_leave('sick','tomorrow','2026-12-24','x')[2] is not None)
    check('end before start rejected', bot.validate_leave('sick','2026-12-25','2026-12-24','x',date(2026,12,23))[2] is not None)
    check('empty reason rejected', bot.validate_leave('sick','2026-12-24','2026-12-24','  ',date(2026,12,23))[2] is not None)
    check('unknown type rejected', bot.validate_leave('casual','2026-12-24','2026-12-24','x',date(2026,12,23))[2] is not None)
    # Saturday 26 Dec 2026 is the team holiday
    check('Saturday excluded from leave days', bot.leave_days_between('2026-12-25','2026-12-27')==['2026-12-25','2026-12-27'])

    # /leave is limited to the leave channel and replies privately
    i=FakeInteraction(EMPLOYEE, channel_id=999); await bot.start_leave(i)
    check('/leave outside leave channel refused', 'request leave in' in i.response.replies[0][0])
    i=FakeInteraction(EMPLOYEE, channel_id=200); await bot.start_leave(i)
    check('/leave shows private type picker', i.response.replies[0][1].get('ephemeral') is True and isinstance(i.response.replies[0][1].get('view'), bot.LeaveTypeView))

    # Submit three requests through the modal: sick, personal, then emergency
    async def submit(uid, kind, s, e, reason):
        m=bot.LeaveModal(kind); m.start._value=s; m.end._value=e; m.reason._value=reason
        it=FakeInteraction(uid, channel_id=200); await m.on_submit(it); return it
    r1=await submit(EMPLOYEE,'sick','2026-12-28','2026-12-28','Fever')
    r2=await submit(OTHER,'personal','2026-12-29','2026-12-30','Family event')
    r3=await submit(EMPLOYEE,'emergency','2026-12-24','2026-12-24','Hospital visit for family')
    ids={r['kind']+str(r['user']):r['id'] for r in (bot.get_leave(x[0]) for x in bot.db.execute('SELECT id FROM leaves'))}
    sick, personal, emerg = ids[f'sick{EMPLOYEE}'], ids[f'personal{OTHER}'], ids[f'emergency{EMPLOYEE}']
    check('submission confirmed privately', r3.response.replies[0][1].get('ephemeral') is True and 'Operation Manager' in r3.response.replies[0][0])
    cards=review_cards()
    check('three review cards posted in review channel', len(cards)==3)
    e_card=bot.leave_card(bot.get_leave(emerg))
    check('emergency card flagged urgent', e_card.title.startswith('🚨 URGENT') and any('Urgent' in f.value for f in e_card.fields))
    check('review card has Approve and Deny buttons', [getattr(c.item,'label',None) for c in cards[0][2].children]==['Approve','Deny'])
    check('all requests start pending', all(bot.get_leave(x)['status']=='pending' for x in (sick,personal,emerg)))
    check('pending leave not logged as leave days', bot.db.execute('SELECT COUNT(*) FROM leave_days').fetchone()[0]==0)
    check('pending leave not posted to daily-log', len(log_cards())==0)

    # Overlap rejected
    r=await submit(EMPLOYEE,'sick','2026-12-24','2026-12-24','Again')
    check('overlapping request rejected', 'already have' in r.response.replies[0][0])

    # Queue: emergency first even though submitted last
    q=[x['id'] for x in bot.pending_leaves()]
    check('pending queue lists emergency first, then oldest', q==[emerg,sick,personal])
    check('queue text marks emergency', bot.queue_text(bot.pending_leaves()).splitlines()[1].startswith('1. 🚨'))

    # Non-manager cannot approve
    btn=await bot.LeaveDecisionButton.from_custom_id(None,None,__import__('re').match(bot.LeaveDecisionButton.__discord_ui_compiled_template__, f'gt:leave:approve:{emerg}'))
    i=FakeInteraction(OTHER, roles=()); await btn.callback(i)
    check('non-manager approve refused', 'Only the Operation Manager' in i.response.replies[0][0] and bot.get_leave(emerg)['status']=='pending')

    # Manager approves emergency
    i=FakeInteraction(MANAGER, roles=(400,)); await btn.callback(i)
    r=bot.get_leave(emerg)
    check('manager approve sets approved', r['status']=='approved' and r['decided_by']==MANAGER)
    check('approved leave days stored', bot.approved_leave_on(EMPLOYEE,'2026-12-24')=='emergency')
    lc=log_cards()
    check('approved leave posted once to daily-log', len(lc)==1 and lc[0][1]=='🏖️ Leave Approved')
    check('requester DM notified of approval', dms.get(EMPLOYEE) and 'approved' in dms[EMPLOYEE][-1])
    check('review card updated to approved with buttons disabled', any(kw.get('embed') and kw['embed'].title.startswith('✅ Leave Approved') and all(getattr(b,'item',b).disabled for b in kw['view'].children) for _,_,kw in edits))
    check('manager told decision saved', any('approved' in (c or '') for c,_ in i.followup.resp.replies))

    # Second click does nothing
    i=FakeInteraction(MANAGER, roles=(400,)); await btn.callback(i)
    check('second decision refused', 'already approved' in i.response.replies[0][0] and len(log_cards())==1)

    # Manager denies sick leave with a note; Deny opens a modal first
    deny=bot.LeaveDecisionButton('deny', sick)
    i=FakeInteraction(MANAGER, roles=(400,)); await deny.callback(i)
    check('deny opens optional-note modal', isinstance(i.response.modal, bot.DenyModal))
    dm=i.response.modal; dm.note._value='Please plan sick leave in advance when possible'
    i=FakeInteraction(MANAGER, roles=(400,)); await dm.on_submit(i)
    check('denied status saved with note', bot.get_leave(sick)['status']=='denied' and bot.get_leave(sick)['note'])
    check('denied leave not stored as leave days', bot.approved_leave_on(EMPLOYEE,'2026-12-28') is None)
    check('denied leave not posted to daily-log', len(log_cards())==1)
    check('requester DM notified of denial with note', 'denied' in dms[EMPLOYEE][-1] and 'Manager note' in dms[EMPLOYEE][-1])

    # Approve personal leave where the employee has DMs closed
    i=FakeInteraction(MANAGER, roles=(400,)); await bot.LeaveDecisionButton('approve', personal).callback(i)
    check('approval works when DM fails, manager warned', bot.get_leave(personal)['status']=='approved' and any('could not DM' in (c or '') for c,_ in i.followup.resp.replies))
    check('personal leave days stored, Saturday excluded', [d for _,_,d,_ in bot.approved_leave_days('2026-12-01','2026-12-31',OTHER)]==['2026-12-29','2026-12-30'])

    # History
    h=bot.leave_history()
    check('history lists decided requests only', {x['id'] for x in h}=={emerg,sick,personal} and not bot.pending_leaves())
    check('history filter by member', {x['id'] for x in bot.leave_history(OTHER)}=={personal})
    check('history filter by status', [x['id'] for x in bot.leave_history(status='denied')]==[sick])

    # Persistence across a restart: reopen the database through a fresh import
    spec2=importlib.util.spec_from_file_location('bot_restart', os.path.join(ROOT,'bot.py')); b2=importlib.util.module_from_spec(spec2); spec2.loader.exec_module(b2)
    check('leave records survive restart', b2.get_leave(emerg)['status']=='approved' and b2.approved_leave_on(EMPLOYEE,'2026-12-24')=='emergency')
    v=bot.review_view(emerg)
    check('decision buttons are persistent (timeout None, fixed custom_id)', v.timeout is None and v.is_persistent() and bot.LeavePanelView().is_persistent())
    check('dynamic button custom_ids match templates', bot.LeaveDecisionButton('deny',5).custom_id=='gt:leave:deny:5')

    # A user ID in LEAVE_MANAGER_ROLE_ID also works, with no manager role
    os.environ['LEAVE_MANAGER_ROLE_ID']=str(MANAGER)
    check('manager user ID is recognized', bot.is_manager(FakeInteraction(MANAGER).user))
    check('other user is not manager by user ID', not bot.is_manager(FakeInteraction(EMPLOYEE).user))
    check('old role ID no longer grants manager', not bot.is_manager(FakeInteraction(EMPLOYEE, roles=(400,)).user))
    os.environ['LEAVE_MANAGER_ROLE_ID']='400'
    check('manager role ID still works', bot.is_manager(FakeInteraction(MANAGER, roles=(400,)).user))
    check('user ID alone is not manager when a role is set', not bot.is_manager(FakeInteraction(MANAGER).user))

    # Existing clock-in/clock-out helpers still work
    bot.db.execute('INSERT INTO assignments VALUES(?,?,?)',(EMPLOYEE,555,'Anny')); bot.db.commit()
    bot.start(EMPLOYEE, 1000.0); bot.stop(EMPLOYEE, 4600.0)
    row=bot.db.execute('SELECT start,end FROM sessions WHERE user=?',(EMPLOYEE,)).fetchone()
    check('clock-in/clock-out sessions unchanged', row==(1000.0,4600.0) and bot.assigned(EMPLOYEE)==555)
    cmds=sorted(c.name for c in bot.bot.tree.get_commands(guild=bot.scope))
    check('commands registered', cmds==sorted(['assign','unassign','hours','attendance','export','leave','myleaves','leavepanel','leavequeue','leavehistory','leaveexport']))
    print('commands:', cmds)

asyncio.run(main())
failed=[n for n,ok in results if not ok]
print(f'{len(results)-len(failed)}/{len(results)} checks passed')
sys.exit(1 if failed else 0)
