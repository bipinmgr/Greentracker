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
    msg=f'**{period.title()} attendance (Nepal time)**\n'+'\n'.join(f'{n}: {fmt(s)}' for n,s in totals.values()); await i.response.send_message(msg[:1900],ephemeral=True)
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
bot.run(os.environ['DISCORD_TOKEN'])
