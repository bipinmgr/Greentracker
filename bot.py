import os, sqlite3, time, csv, io, logging
from datetime import datetime, timedelta, time as dt_time
from zoneinfo import ZoneInfo
import discord
from discord.ext import commands, tasks
from discord import app_commands
from dotenv import load_dotenv
load_dotenv()
GUILD=int(os.environ['DISCORD_GUILD_ID']); TZ=ZoneInfo('Asia/Kathmandu')
path=os.getenv('DB_PATH','attendance.db'); os.makedirs(os.path.dirname(os.path.abspath(path)),exist_ok=True)
db=sqlite3.connect(path)
db.executescript('''CREATE TABLE IF NOT EXISTS assignments(user INTEGER PRIMARY KEY, channel INTEGER NOT NULL UNIQUE, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(id INTEGER PRIMARY KEY, user INTEGER NOT NULL, start REAL NOT NULL, end REAL, verified REAL NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS one_open ON sessions(user) WHERE end IS NULL;'''); db.commit()
intents=discord.Intents.default(); intents.voice_states=True
class Bot(commands.Bot):
    async def setup_hook(self):
        # Persistent leave buttons keep working after a restart.
        self.add_dynamic_items(LeaveDecisionButton,LeavePanelButton)
        await self.tree.sync(guild=discord.Object(id=GUILD))
bot=Bot(command_prefix='!',intents=intents); scope=discord.Object(id=GUILD)
ready=False

def start(u,t):
    db.execute('INSERT OR IGNORE INTO sessions(user,start,verified) VALUES(?,?,?)',(u,t,t)); db.commit()
def stop(u,t):
    db.execute('UPDATE sessions SET end=MAX(start,?) WHERE user=? AND end IS NULL',(t,u)); db.commit()
def assigned(u):
    r=db.execute('SELECT channel FROM assignments WHERE user=?',(u,)).fetchone(); return r[0] if r else None

def reconcile():
    g=bot.get_guild(GUILD)
    if not g or g.unavailable: return
    now=time.time()
    for u,c in db.execute('SELECT user,channel FROM assignments').fetchall():
        ch=g.get_channel(c); present=ch is not None and u in getattr(ch,'voice_states',{})
        if present: start(u,now)
        else: db.execute('UPDATE sessions SET end=verified WHERE user=? AND end IS NULL',(u,))
        if present: db.execute('UPDATE sessions SET verified=? WHERE user=? AND end IS NULL',(now,u))
    db.commit()
@tasks.loop(seconds=30)
async def heartbeat():
    if ready and bot.is_ready(): reconcile()
@bot.event
async def on_ready():
    global ready
    # Never silently count an unobserved outage as work.
    if not ready:
        db.execute('UPDATE sessions SET end=verified WHERE end IS NULL'); db.commit()
    ready=True; reconcile()
    if not heartbeat.is_running(): heartbeat.start()
    if leave_ready(): await check_review_privacy()
    print(f'Online: {bot.user}',flush=True)
@bot.event
async def on_disconnect():
    global ready
    ready=False
@bot.event
async def on_resumed():
    global ready
    db.execute('UPDATE sessions SET end=verified WHERE end IS NULL'); db.commit(); ready=True; reconcile()
def detailed(seconds):
    seconds=max(0,int(seconds)); h,rem=divmod(seconds,3600); m,sec=divmod(rem,60)
    return f'{h}h {m}m {sec}s'

def localtime(t):
    return datetime.fromtimestamp(t,TZ).strftime('%d %b %Y, %I:%M:%S %p')

async def post_log(member, channel, now, started=None):
    raw=os.getenv('LOG_CHANNEL_ID','').strip()
    if not raw: return
    try:
        dest=member.guild.get_channel(int(raw))
        if not isinstance(dest,discord.TextChannel):
            logging.warning('LOG_CHANNEL_ID does not identify a visible text channel in this server'); return
        joined=started is None
        e=discord.Embed(title='🟢 Clocked In' if joined else '🔴 Clocked Out',
            description=f'{member.mention} has {"joined" if joined else "left"} voice channel **{discord.utils.escape_markdown(channel.name)}**.',
            color=0x43b581 if joined else 0xed4245)
        e.add_field(name='Clock-in',value=localtime(now if joined else started),inline=False)
        if not joined:
            e.add_field(name='Clock-out',value=localtime(now),inline=False)
            e.add_field(name='Time spent',value=detailed(now-started),inline=False)
            e.add_field(name="Today's total",value=detailed(sum(r[-1] for r in rows('today',member.id))),inline=False)
            e.add_field(name='Monthly total',value=detailed(sum(r[-1] for r in rows('month',member.id))),inline=False)
        e.set_footer(text='Green Mails Attendance • Nepal time')
        await dest.send(embed=e,allowed_mentions=discord.AllowedMentions.none())
    except (ValueError,discord.HTTPException):
        logging.exception('Attendance saved, but notification could not be sent')

@bot.event
async def on_voice_state_update(member,before,after):
    if member.guild.id!=GUILD or member.bot or not ready: return
    a=assigned(member.id)
    if a is None: return
    old=before.channel.id if before.channel else None; new=after.channel.id if after.channel else None
    if old==new: return
    now=time.time()
    if old==a:
        session=db.execute('SELECT start FROM sessions WHERE user=? AND end IS NULL',(member.id,)).fetchone()
        stop(member.id,now)
        if session: await post_log(member,before.channel,now,session[0])
    if new==a:
        session=db.execute('SELECT start FROM sessions WHERE user=? AND end IS NULL',(member.id,)).fetchone()
        start(member.id,now)
        if not session: await post_log(member,after.channel,now)

def admin(i): return i.user.guild_permissions.manage_guild
@bot.tree.command(name='assign',description='Assign one employee to their private work voice channel',guild=scope)
@app_commands.default_permissions(manage_guild=True)
async def assign(i:discord.Interaction, member:discord.Member, channel:discord.VoiceChannel):
    if not admin(i): return await i.response.send_message('Admin only.',ephemeral=True)
    if member.bot: return await i.response.send_message('Choose a human employee.',ephemeral=True)
    other=db.execute('SELECT user FROM assignments WHERE channel=? AND user<>?',(channel.id,member.id)).fetchone()
    if other: return await i.response.send_message('Channel already assigned.',ephemeral=True)
    stop(member.id,time.time()); db.execute('INSERT INTO assignments VALUES(?,?,?) ON CONFLICT(user) DO UPDATE SET channel=excluded.channel,name=excluded.name',(member.id,channel.id,member.display_name)); db.commit(); reconcile()
    await i.response.send_message(f'Assigned {member.display_name} to {channel.name}.',ephemeral=True)
@bot.tree.command(name='unassign',description='Stop tracking an employee',guild=scope)
@app_commands.default_permissions(manage_guild=True)
async def unassign(i:discord.Interaction,member:discord.Member):
    if not admin(i): return await i.response.send_message('Admin only.',ephemeral=True)
    stop(member.id,time.time()); db.execute('DELETE FROM assignments WHERE user=?',(member.id,)); db.commit(); await i.response.send_message('Tracking disabled; history retained.',ephemeral=True)

def bounds(period):
    today=datetime.now(TZ).date(); d=today
    if period=='week': d=today-timedelta(days=today.weekday())
    if period=='month': d=today.replace(day=1)
    return datetime.combine(d,dt_time.min,TZ).timestamp(),time.time()
def rows(period,user=None):
    lo,hi=bounds(period)
    q='SELECT s.user,COALESCE(a.name,CAST(s.user AS TEXT)),s.start,s.end,s.verified FROM sessions s LEFT JOIN assignments a ON a.user=s.user WHERE s.start<? AND COALESCE(s.end,s.verified)>?'; args=[hi,lo]
    if user is not None: q+=' AND s.user=?';args.append(user)
    for u,n,st,en,v in db.execute(q+' ORDER BY s.start',args):
        actual=min(hi,en if en is not None else v); begin=max(lo,st)
        yield u,n,begin,actual,en is None,max(0,actual-begin)
def fmt(s):
    m=int(s//60);return f'{m//60}h {m%60:02d}m'
periods=[app_commands.Choice(name=x.title(),value=x) for x in ['today','week','month']]
@bot.tree.command(name='hours',description='View your recorded hours',guild=scope)
@app_commands.choices(period=periods)
async def hours(i:discord.Interaction,period:str='today'):
    total=sum(r[-1] for r in rows(period,i.user.id)); await i.response.send_message(f'{period.title()}: {fmt(total)} (Nepal time)',ephemeral=True)
@bot.tree.command(name='attendance',description='Admin attendance summary',guild=scope)
@app_commands.default_permissions(manage_guild=True)
@app_commands.choices(period=periods)
async def attendance(i:discord.Interaction,period:str='today'):
    if not admin(i): return await i.response.send_message('Admin only.',ephemeral=True)
    totals={u:[n,0] for u,n in db.execute('SELECT user,name FROM assignments')}
    for u,n,*rest in rows(period): totals.setdefault(u,[n,0])[1]+=rest[-1]
    lo,hi=period_days(period); workdays=period_workdays(lo,hi)
    leave={}
    for u,n,d,k in approved_leave_days(lo,hi):
        if d in workdays: leave.setdefault(u,[]).append((d,k))
        totals.setdefault(u,[n,0])
    # Expected hours = daily target x working days (Saturdays and approved leave days excluded). Pending/denied leave is not in leave_days.
    lines=[]
    for u,(n,s) in totals.items():
        lv=leave.get(u,[]); exp=max(0,len(workdays)-len(lv))*daily_target(n)
        line=f'{n}: {fmt(s)} / {fmt(exp*3600)} expected ({len(workdays)-len(lv)} working day{"" if len(workdays)-len(lv)==1 else "s"})'
        if lv: line+=f' · 🏖️ leave {len(lv)} day{"" if len(lv)==1 else "s"}: '+', '.join(f'{d} ({LEAVE_TYPES[k]})' for d,k in lv)
        lines.append(line)
    msg=f'**{period.title()} attendance (Nepal time)**\n'+'\n'.join(lines)
    await i.response.send_message(msg[:1900],ephemeral=True)
@bot.tree.command(name='export',description='Export attendance sessions to CSV',guild=scope)
@app_commands.default_permissions(manage_guild=True)
@app_commands.choices(period=periods)
async def export(i:discord.Interaction,period:str='month'):
    if not admin(i): return await i.response.send_message('Admin only.',ephemeral=True)
    f=io.StringIO();w=csv.writer(f);w.writerow(['User ID','Employee','Start Nepal time','End or last verified Nepal time','Status','Minutes'])
    for u,n,st,en,active,s in rows(period):
        if n.startswith(('=','+','-','@','\t','\r')): n="'"+n
        w.writerow([str(u),n,datetime.fromtimestamp(st,TZ).isoformat(),datetime.fromtimestamp(en,TZ).isoformat(),'Open' if active else 'Closed',round(s/60,2)])
    await i.response.send_message(file=discord.File(io.BytesIO(f.getvalue().encode('utf-8-sig')),filename=f'attendance-{period}.csv'),ephemeral=True)
# ---- Leave management ----
# Every leave request needs approval from the Operation Manager. LEAVE_MANAGER_ROLE_ID is either the Operation Manager role ID or that person's user ID. Nothing is auto-approved.
LEAVE_TYPES={'emergency':'Emergency','sick':'Sick','personal':'Personal'}
LEAVE_MAX_DAYS=60

def env_id(name):
    raw=os.getenv(name,'').strip()
    try: return int(raw) if raw else None
    except ValueError: logging.warning('%s is not a valid Discord ID',name); return None
def leave_ready(): return all(env_id(n) for n in ('LEAVE_CHANNEL_ID','LEAVE_REVIEW_CHANNEL_ID','LEAVE_MANAGER_ROLE_ID'))

db.executescript('''CREATE TABLE IF NOT EXISTS leaves(id INTEGER PRIMARY KEY, user INTEGER NOT NULL, name TEXT NOT NULL, kind TEXT NOT NULL, start TEXT NOT NULL, end TEXT NOT NULL, reason TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending', created REAL NOT NULL, decided REAL, decided_by INTEGER, note TEXT, review_message INTEGER, logged INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS leaves_status ON leaves(status);
CREATE TABLE IF NOT EXISTS leave_days(leave INTEGER NOT NULL, user INTEGER NOT NULL, day TEXT NOT NULL, kind TEXT NOT NULL, PRIMARY KEY(user,day));
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);'''); db.commit()

def get_setting(k):
    r=db.execute('SELECT value FROM settings WHERE key=?',(k,)).fetchone(); return r[0] if r else None
def set_setting(k,v):
    db.execute('INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(k,str(v))); db.commit()

def is_manager(member):
    manager=env_id('LEAVE_MANAGER_ROLE_ID')
    if manager is None: return False
    if getattr(member,'id',None)==manager: return True
    return any(r.id==manager for r in getattr(member,'roles',[]))
def parse_date(text):
    text=(text or '').strip()
    for f in ('%Y-%m-%d','%d-%m-%Y','%d/%m/%Y','%Y/%m/%d'):
        try: return datetime.strptime(text,f).date()
        except ValueError: pass
    return None
def validate_leave(kind,start,end,reason,today=None):
    today=today or datetime.now(TZ).date()
    if kind not in LEAVE_TYPES: return None,None,'Choose emergency, sick or personal leave.'
    s,e=parse_date(start),parse_date(end)
    if not s or not e: return None,None,'Use dates like 2026-12-24 (YYYY-MM-DD) or 24-12-2026.'
    if e<s: return None,None,'The end date cannot be before the start date.'
    if (e-s).days+1>LEAVE_MAX_DAYS: return None,None,f'One request can cover at most {LEAVE_MAX_DAYS} days.'
    if e<today-timedelta(days=31): return None,None,'That leave ended more than 31 days ago. Ask the Operation Manager directly.'
    if not (reason or '').strip(): return None,None,'Please give a reason.'
    return s,e,None
def leave_days_between(s,e):
    # Saturday is the team holiday, so it is not counted as a leave day.
    d=datetime.strptime(s,'%Y-%m-%d').date(); last=datetime.strptime(e,'%Y-%m-%d').date(); out=[]
    while d<=last:
        if d.weekday()!=5: out.append(d.isoformat())
        d+=timedelta(days=1)
    return out
def day_label(d): return datetime.strptime(d,'%Y-%m-%d').strftime('%a, %d %b %Y')
def dates_label(s,e):
    n=len(leave_days_between(s,e)); span=day_label(s) if s==e else f'{day_label(s)} to {day_label(e)}'
    return f'{span} ({n} working day{"" if n==1 else "s"})'
def overlap(user,s,e):
    return db.execute("SELECT id,status FROM leaves WHERE user=? AND status IN ('pending','approved') AND start<=? AND end>=? ORDER BY id",(user,e,s)).fetchone()
def create_leave(user,name,kind,s,e,reason,now=None):
    cur=db.execute('INSERT INTO leaves(user,name,kind,start,end,reason,created) VALUES(?,?,?,?,?,?,?)',(user,name,kind,s.isoformat(),e.isoformat(),reason.strip()[:1000],now or time.time())); db.commit(); return cur.lastrowid
def get_leave(rid):
    c=db.execute('SELECT id,user,name,kind,start,end,reason,status,created,decided,decided_by,note,review_message,logged FROM leaves WHERE id=?',(rid,))
    r=c.fetchone(); return dict(zip([d[0] for d in c.description],r)) if r else None
def decide_leave(rid,decision,by,note=None,now=None):
    # Only a pending request can be decided, so a second click or two managers at once cannot decide it twice.
    if decision not in ('approved','denied'): raise ValueError(decision)
    cur=db.execute("UPDATE leaves SET status=?,decided=?,decided_by=?,note=? WHERE id=? AND status='pending'",(decision,now or time.time(),by,(note or '').strip()[:500] or None,rid))
    if cur.rowcount!=1: db.commit(); return False
    if decision=='approved':
        r=get_leave(rid)
        db.executemany('INSERT OR IGNORE INTO leave_days(leave,user,day,kind) VALUES(?,?,?,?)',[(rid,r['user'],d,r['kind']) for d in leave_days_between(r['start'],r['end'])])
    db.commit(); return True
def pending_leaves():
    # Emergency first, then oldest first.
    c=db.execute("SELECT id FROM leaves WHERE status='pending' ORDER BY (kind='emergency') DESC, created ASC, id ASC")
    return [get_leave(r[0]) for r in c.fetchall()]
def leave_history(user=None,status=None,limit=15):
    q="SELECT id FROM leaves WHERE status<>'pending'"; args=[]
    if user is not None: q+=' AND user=?'; args.append(user)
    if status: q+=' AND status=?'; args.append(status)
    return [get_leave(r[0]) for r in db.execute(q+' ORDER BY decided DESC, id DESC LIMIT ?',args+[limit]).fetchall()]
def approved_leave_on(user,day):
    r=db.execute('SELECT kind FROM leave_days WHERE user=? AND day=?',(user,day)).fetchone(); return r[0] if r else None
def approved_leave_days(lo,hi,user=None):
    q='SELECT d.user,COALESCE(a.name,CAST(d.user AS TEXT)),d.day,d.kind FROM leave_days d LEFT JOIN assignments a ON a.user=d.user WHERE d.day>=? AND d.day<=?'; args=[lo,hi]
    if user is not None: q+=' AND d.user=?'; args.append(user)
    return db.execute(q+' ORDER BY d.day,2',args).fetchall()
DAILY_TARGET_HOURS=3.0; PERSON_TARGET_HOURS={'anny':1.5,'anala nakarmi':1.5}
def daily_target(name): return PERSON_TARGET_HOURS.get((name or '').strip().lower(),DAILY_TARGET_HOURS)
def period_workdays(lo,hi):
    # Nepal days from lo to hi, Saturday (team holiday) excluded.
    d=datetime.strptime(lo,'%Y-%m-%d').date(); last=datetime.strptime(hi,'%Y-%m-%d').date(); out=set()
    while d<=last:
        if d.weekday()!=5: out.add(d.isoformat())
        d+=timedelta(days=1)
    return out
def period_days(period):
    today=datetime.now(TZ).date(); d=today
    if period=='week': d=today-timedelta(days=today.weekday())
    if period=='month': d=today.replace(day=1)
    return d.isoformat(),today.isoformat()

def leave_card(r):
    urgent=r['kind']=='emergency'
    titles={'pending':('🚨 URGENT · Emergency Leave Request' if urgent else '📝 Leave Request'),'approved':'✅ Leave Approved','denied':'❌ Leave Denied'}
    colors={'pending':0xed4245 if urgent else 0xfee75c,'approved':0x43b581,'denied':0x99aab5}
    e=discord.Embed(title=f"{titles[r['status']]} #{r['id']}",description=f"<@{r['user']}> ({discord.utils.escape_markdown(r['name'])})",color=colors[r['status']])
    e.add_field(name='Type',value=LEAVE_TYPES[r['kind']]+(' · 🚨 Urgent' if urgent else ''),inline=True)
    e.add_field(name='Status',value={'pending':'⏳ Pending approval','approved':'✅ Approved','denied':'❌ Denied'}[r['status']],inline=True)
    e.add_field(name='Dates',value=dates_label(r['start'],r['end']),inline=False)
    e.add_field(name='Reason',value=discord.utils.escape_markdown(r['reason'])[:1000],inline=False)
    e.add_field(name='Requested',value=localtime(r['created']),inline=False)
    if r['status']!='pending':
        e.add_field(name='Decided by',value=f"<@{r['decided_by']}> · {localtime(r['decided'])}",inline=False)
        if r['note']: e.add_field(name='Manager note',value=discord.utils.escape_markdown(r['note']),inline=False)
    e.set_footer(text='Green Mails Leave • Nepal time'); return e
def approved_leave_log(r):
    e=discord.Embed(title='🏖️ Leave Approved',description=f"<@{r['user']}> is on approved **{LEAVE_TYPES[r['kind']].lower()} leave**.",color=0x5865f2)
    e.add_field(name='Start date',value=day_label(r['start']),inline=False)
    e.add_field(name='End date',value=day_label(r['end']),inline=False)
    days=leave_days_between(r['start'],r['end']); span=(datetime.strptime(r['end'],'%Y-%m-%d')-datetime.strptime(r['start'],'%Y-%m-%d')).days+1
    e.add_field(name='Leave days',value=f'{len(days)} (Saturdays excluded)' if len(days)!=span else str(len(days)),inline=False)
    e.add_field(name='Type',value=LEAVE_TYPES[r['kind']],inline=False)
    e.add_field(name='Approved by',value=f"<@{r['decided_by']}>",inline=False)
    e.add_field(name='Request',value=f"#{r['id']}",inline=False)
    e.set_footer(text='Green Mails Attendance • Nepal time'); return e
def decision_dm(r):
    span=day_label(r['start']) if r['start']==r['end'] else f"{day_label(r['start'])} to {day_label(r['end'])}"
    if r['status']=='approved': msg=f"✅ Your {LEAVE_TYPES[r['kind']].lower()} leave request #{r['id']} ({span}) was **approved** by the Operation Manager. It is now recorded in Green Tracker."
    else: msg=f"❌ Your {LEAVE_TYPES[r['kind']].lower()} leave request #{r['id']} ({span}) was **denied** by the Operation Manager."
    if r['note']: msg+=f"\nManager note: {r['note']}"
    return msg
def queue_text(pending):
    if not pending: return '**📋 Pending leave requests**\nNo pending leave requests.'
    lines=['**📋 Pending leave requests** (🚨 emergency first, then oldest first)']
    for n,r in enumerate(pending,1):
        lines.append(f"{n}. {'🚨 ' if r['kind']=='emergency' else ''}**#{r['id']}** {discord.utils.escape_markdown(r['name'])} · {LEAVE_TYPES[r['kind']]} · {dates_label(r['start'],r['end'])} · requested {localtime(r['created'])}")
    return '\n'.join(lines)[:1900]
def history_text(items,title):
    if not items: return f'**{title}**\nNo decided leave requests yet.'
    lines=[f'**{title}**']
    for r in items:
        lines.append(f"{'✅' if r['status']=='approved' else '❌'} **#{r['id']}** {discord.utils.escape_markdown(r['name'])} · {LEAVE_TYPES[r['kind']]} · {dates_label(r['start'],r['end'])} · {r['status']} {localtime(r['decided'])}"+(f" · note: {discord.utils.escape_markdown(r['note'])}" if r['note'] else ''))
    return '\n'.join(lines)[:1900]

def review_view(rid):
    v=discord.ui.View(timeout=None); v.add_item(LeaveDecisionButton('approve',rid)); v.add_item(LeaveDecisionButton('deny',rid)); return v
def closed_view():
    v=discord.ui.View(timeout=None)
    v.add_item(discord.ui.Button(label='Approve',style=discord.ButtonStyle.success,disabled=True,custom_id='gt:leave:closed:approve'))
    v.add_item(discord.ui.Button(label='Deny',style=discord.ButtonStyle.danger,disabled=True,custom_id='gt:leave:closed:deny')); return v

async def refresh_queue(guild):
    cid=env_id('LEAVE_REVIEW_CHANNEL_ID'); ch=guild.get_channel(cid) if guild and cid else None
    if not isinstance(ch,discord.TextChannel): return
    text=queue_text(pending_leaves()); mid=get_setting('queue_message')
    try:
        if mid:
            try: await ch.get_partial_message(int(mid)).edit(content=text,allowed_mentions=discord.AllowedMentions.none()); return
            except discord.NotFound: pass
        msg=await ch.send(text,allowed_mentions=discord.AllowedMentions.none()); set_setting('queue_message',msg.id)
        try: await msg.pin()
        except discord.HTTPException: pass
    except discord.HTTPException: logging.exception('Could not update the leave queue message')
async def update_review_card(guild,r):
    cid=env_id('LEAVE_REVIEW_CHANNEL_ID'); ch=guild.get_channel(cid) if guild and cid else None
    if not isinstance(ch,discord.TextChannel) or not r['review_message']: return
    try: await ch.get_partial_message(r['review_message']).edit(embed=leave_card(r),view=closed_view() if r['status']!='pending' else review_view(r['id']))
    except discord.HTTPException: logging.exception('Could not update leave card #%s',r['id'])
async def log_approved_leave(guild,r):
    # Record approved leave in the daily-log channel (LOG_CHANNEL_ID, 🐸-daily-log) so Josh can read it.
    raw=os.getenv('LOG_CHANNEL_ID','').strip()
    if not raw or r['status']!='approved' or r['logged']: return
    try:
        dest=guild.get_channel(int(raw))
        if not isinstance(dest,discord.TextChannel):
            logging.warning('LOG_CHANNEL_ID does not identify a visible text channel in this server'); return
        await dest.send(embed=approved_leave_log(r),allowed_mentions=discord.AllowedMentions.none())
        db.execute('UPDATE leaves SET logged=1 WHERE id=?',(r['id'],)); db.commit()
    except (ValueError,discord.HTTPException): logging.exception('Leave #%s approved, but the daily-log card could not be sent',r['id'])
async def notify_requester(r):
    try:
        user=bot.get_user(r['user']) or await bot.fetch_user(r['user']); await user.send(decision_dm(r)); return True
    except discord.HTTPException: logging.warning('Could not DM leave decision for #%s',r['id']); return False
async def finish_decision(i,rid,decision,note=None):
    if not decide_leave(rid,decision,i.user.id,note):
        r=get_leave(rid); msg=f"Leave request #{rid} was already {r['status']}." if r else 'Leave request not found.'
        return await (i.followup.send(msg,ephemeral=True) if i.response.is_done() else i.response.send_message(msg,ephemeral=True))
    if not i.response.is_done(): await i.response.defer(ephemeral=True)
    r=get_leave(rid); g=i.guild or bot.get_guild(GUILD)
    await update_review_card(g,r); await log_approved_leave(g,r); await refresh_queue(g)
    sent=await notify_requester(r)
    await i.followup.send(f"Leave request #{rid} {decision}."+('' if sent else ' I could not DM the employee; please tell them directly.'),ephemeral=True)

class LeaveTypeSelect(discord.ui.Select):
    def __init__(self):
        super().__init__(placeholder='Choose leave type',options=[discord.SelectOption(label='Emergency',value='emergency',emoji='🚨',description='Urgent: shown first to the Operation Manager'),discord.SelectOption(label='Sick',value='sick',emoji='🤒'),discord.SelectOption(label='Personal',value='personal',emoji='🗓️')])
    async def callback(self,i): await i.response.send_modal(LeaveModal(self.values[0]))
class LeaveTypeView(discord.ui.View):
    def __init__(self): super().__init__(timeout=300); self.add_item(LeaveTypeSelect())
class LeaveModal(discord.ui.Modal):
    start=discord.ui.TextInput(label='Start date',placeholder='YYYY-MM-DD, e.g. 2026-12-24',max_length=10)
    end=discord.ui.TextInput(label='End date (same as start for one day)',placeholder='YYYY-MM-DD',max_length=10)
    reason=discord.ui.TextInput(label='Reason',style=discord.TextStyle.paragraph,max_length=1000)
    def __init__(self,kind):
        super().__init__(title=f'{LEAVE_TYPES[kind]} leave request',timeout=600); self.kind=kind
    async def on_submit(self,i):
        s,e,err=validate_leave(self.kind,self.start.value,self.end.value,self.reason.value)
        if err: return await i.response.send_message(err,ephemeral=True)
        clash=overlap(i.user.id,s.isoformat(),e.isoformat())
        if clash: return await i.response.send_message(f'You already have a {clash[1]} leave request (#{clash[0]}) covering those dates.',ephemeral=True)
        cid=env_id('LEAVE_REVIEW_CHANNEL_ID'); ch=i.guild.get_channel(cid) if cid and i.guild else None
        if not isinstance(ch,discord.TextChannel): return await i.response.send_message('Leave review channel is not set up. Please tell the Operation Manager.',ephemeral=True)
        rid=create_leave(i.user.id,i.user.display_name,self.kind,s,e,self.reason.value)
        try:
            msg=await ch.send(embed=leave_card(get_leave(rid)),view=review_view(rid),allowed_mentions=discord.AllowedMentions.none())
            db.execute('UPDATE leaves SET review_message=? WHERE id=?',(msg.id,rid)); db.commit()
        except discord.HTTPException:
            db.execute('DELETE FROM leaves WHERE id=?',(rid,)); db.commit(); logging.exception('Leave request could not be posted for review')
            return await i.response.send_message('Your request could not be sent to the Operation Manager. Please try again later.',ephemeral=True)
        await refresh_queue(i.guild)
        await i.response.send_message(f"Your {LEAVE_TYPES[self.kind].lower()} leave request #{rid} ({dates_label(s.isoformat(),e.isoformat())}) was sent to the Operation Manager for approval. You will get a DM when it is decided.",ephemeral=True)
class DenyModal(discord.ui.Modal):
    note=discord.ui.TextInput(label='Reason for denial (optional)',style=discord.TextStyle.paragraph,required=False,max_length=500)
    def __init__(self,rid): super().__init__(title=f'Deny leave request #{rid}',timeout=600); self.rid=rid
    async def on_submit(self,i):
        if not is_manager(i.user): return await i.response.send_message('Only the Operation Manager can approve or deny leave.',ephemeral=True)
        await finish_decision(i,self.rid,'denied',self.note.value)
class LeaveDecisionButton(discord.ui.DynamicItem[discord.ui.Button],template=r'gt:leave:(?P<action>approve|deny):(?P<rid>[0-9]+)'):
    def __init__(self,action,rid):
        approve=action=='approve'
        super().__init__(discord.ui.Button(label='Approve' if approve else 'Deny',style=discord.ButtonStyle.success if approve else discord.ButtonStyle.danger,custom_id=f'gt:leave:{action}:{rid}'))
        self.action=action; self.rid=int(rid)
    @classmethod
    async def from_custom_id(cls,interaction,item,match): return cls(match['action'],match['rid'])
    async def callback(self,i):
        if not is_manager(i.user): return await i.response.send_message('Only the Operation Manager can approve or deny leave.',ephemeral=True)
        r=get_leave(self.rid)
        if not r: return await i.response.send_message('Leave request not found.',ephemeral=True)
        if r['status']!='pending': return await i.response.send_message(f"Leave request #{self.rid} was already {r['status']}.",ephemeral=True)
        if self.action=='deny': return await i.response.send_modal(DenyModal(self.rid))
        await finish_decision(i,self.rid,'approved')
class LeavePanelButton(discord.ui.DynamicItem[discord.ui.Button],template=r'gt:leave:panel'):
    def __init__(self): super().__init__(discord.ui.Button(label='Request leave',emoji='📝',style=discord.ButtonStyle.primary,custom_id='gt:leave:panel'))
    @classmethod
    async def from_custom_id(cls,interaction,item,match): return cls()
    async def callback(self,i): await start_leave(i)
class LeavePanelView(discord.ui.View):
    def __init__(self): super().__init__(timeout=None); self.add_item(LeavePanelButton())

async def start_leave(i):
    if not leave_ready(): return await i.response.send_message('Leave requests are not set up yet. Please tell the Operation Manager.',ephemeral=True)
    if i.channel_id!=env_id('LEAVE_CHANNEL_ID'): return await i.response.send_message(f'Please request leave in <#{env_id("LEAVE_CHANNEL_ID")}>.',ephemeral=True)
    await i.response.send_message('Choose the type of leave. Only you can see this.',view=LeaveTypeView(),ephemeral=True)

@bot.tree.command(name='leave',description='Request emergency, sick or personal leave',guild=scope)
async def leave(i:discord.Interaction): await start_leave(i)
@bot.tree.command(name='myleaves',description='View your own leave requests',guild=scope)
async def myleaves(i:discord.Interaction):
    items=[get_leave(r[0]) for r in db.execute('SELECT id FROM leaves WHERE user=? ORDER BY id DESC LIMIT 15',(i.user.id,)).fetchall()]
    if not items: return await i.response.send_message('You have no leave requests.',ephemeral=True)
    icons={'pending':'⏳','approved':'✅','denied':'❌'}
    lines=['**Your leave requests**']+[f"{icons[r['status']]} **#{r['id']}** {LEAVE_TYPES[r['kind']]} · {dates_label(r['start'],r['end'])} · {r['status']}" for r in items]
    await i.response.send_message('\n'.join(lines)[:1900],ephemeral=True)
@bot.tree.command(name='leavepanel',description='Post the Request leave button in the leave channel',guild=scope)
@app_commands.default_permissions(manage_guild=True)
async def leavepanel(i:discord.Interaction):
    if not admin(i): return await i.response.send_message('Admin only.',ephemeral=True)
    if not leave_ready(): return await i.response.send_message('Set LEAVE_CHANNEL_ID, LEAVE_REVIEW_CHANNEL_ID and LEAVE_MANAGER_ROLE_ID first.',ephemeral=True)
    ch=i.guild.get_channel(env_id('LEAVE_CHANNEL_ID'))
    if not isinstance(ch,discord.TextChannel): return await i.response.send_message('LEAVE_CHANNEL_ID is not a visible text channel.',ephemeral=True)
    await ch.send('**🏖️ Leave requests**\nClick **Request leave** or type `/leave`, then choose Emergency, Sick or Personal. Every request is reviewed by the Operation Manager.',view=LeavePanelView())
    await i.response.send_message(f'Leave panel posted in {ch.mention}.',ephemeral=True)
@bot.tree.command(name='leavequeue',description='Operation Manager: pending leave requests, emergency first',guild=scope)
async def leavequeue(i:discord.Interaction):
    if not is_manager(i.user): return await i.response.send_message('Only the Operation Manager can view the leave queue.',ephemeral=True)
    await i.response.send_message(queue_text(pending_leaves()),ephemeral=True,allowed_mentions=discord.AllowedMentions.none()); await refresh_queue(i.guild)
@bot.tree.command(name='leavehistory',description='Operation Manager: approved and denied leave history',guild=scope)
@app_commands.choices(status=[app_commands.Choice(name='Approved',value='approved'),app_commands.Choice(name='Denied',value='denied')])
async def leavehistory(i:discord.Interaction,member:discord.Member=None,status:str=None):
    if not is_manager(i.user): return await i.response.send_message('Only the Operation Manager can view leave history.',ephemeral=True)
    title='Leave history'+(f' · {member.display_name}' if member else '')+(f' · {status}' if status else '')
    await i.response.send_message(history_text(leave_history(member.id if member else None,status),title),ephemeral=True,allowed_mentions=discord.AllowedMentions.none())
@bot.tree.command(name='leaveexport',description='Operation Manager: export approved leave days to CSV',guild=scope)
@app_commands.choices(period=periods)
async def leaveexport(i:discord.Interaction,period:str='month'):
    if not is_manager(i.user): return await i.response.send_message('Only the Operation Manager can export leave.',ephemeral=True)
    lo,hi=period_days(period); f=io.StringIO(); w=csv.writer(f); w.writerow(['User ID','Employee','Leave date','Leave type'])
    for u,n,d,k in approved_leave_days(lo,hi):
        if n.startswith(('=','+','-','@','\t','\r')): n="'"+n
        w.writerow([str(u),n,d,LEAVE_TYPES[k]])
    await i.response.send_message(file=discord.File(io.BytesIO(f.getvalue().encode('utf-8-sig')),filename=f'leave-{period}.csv'),ephemeral=True)

async def check_review_privacy():
    g=bot.get_guild(GUILD); cid=env_id('LEAVE_REVIEW_CHANNEL_ID'); ch=g.get_channel(cid) if g and cid else None
    if not isinstance(ch,discord.TextChannel): return
    if ch.permissions_for(g.default_role).view_channel: logging.warning('LEAVE_REVIEW_CHANNEL_ID is visible to @everyone; make it private to the Operation Manager and the bot')
    role=env_id('LEAVE_MANAGER_ROLE_ID')
    for target,ow in ch.overwrites.items():
        if ow.view_channel and getattr(target,'id',None) not in (role,g.me.id) and not (isinstance(target,discord.Member) and target.bot):
            logging.warning('Leave review channel is also visible to %s',target)
    missing=[r['id'] for r in (get_leave(x[0]) for x in db.execute("SELECT id FROM leaves WHERE status='approved' AND logged=0").fetchall())]
    for rid in missing: await log_approved_leave(g,get_leave(rid))

if __name__=='__main__': bot.run(os.environ['DISCORD_TOKEN'])
