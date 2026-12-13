PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS project(id TEXT PRIMARY KEY,name TEXT UNIQUE NOT NULL,paused INTEGER DEFAULT 0,slots INTEGER DEFAULT 3);
CREATE TABLE IF NOT EXISTS person(id TEXT PRIMARY KEY,name TEXT UNIQUE NOT NULL,role TEXT,brief TEXT,kind TEXT,color TEXT);
CREATE TABLE IF NOT EXISTS service(id TEXT PRIMARY KEY,name TEXT NOT NULL,driver TEXT,model TEXT,effort TEXT,enabled INTEGER);
CREATE TABLE IF NOT EXISTS member(p TEXT,who TEXT,role TEXT,service TEXT,active INTEGER,PRIMARY KEY(p,who));
CREATE TABLE IF NOT EXISTS passport(digest TEXT PRIMARY KEY,id TEXT UNIQUE,p TEXT,who TEXT,session TEXT,expires INTEGER,revoked INTEGER DEFAULT 0,created INTEGER);
CREATE TABLE IF NOT EXISTS channel(id TEXT PRIMARY KEY,p TEXT,name TEXT,topic TEXT,UNIQUE(p,name));
CREATE TABLE IF NOT EXISTS message(id TEXT PRIMARY KEY,p TEXT,c TEXT,parent TEXT,who TEXT,author TEXT,session TEXT,body TEXT,created INTEGER,blob TEXT,targets TEXT);
CREATE INDEX IF NOT EXISTS by_project ON message(p,created);
CREATE TABLE IF NOT EXISTS asset(id TEXT PRIMARY KEY,p TEXT,name TEXT,sha TEXT,size INTEGER,media TEXT,created INTEGER,storage TEXT);
CREATE TABLE IF NOT EXISTS seen(p TEXT,c TEXT,who TEXT,session TEXT,last INTEGER,PRIMARY KEY(p,c,who,session));
CREATE TABLE IF NOT EXISTS reactions(p TEXT,msg TEXT,who TEXT,value TEXT,PRIMARY KEY(msg,who));
CREATE TABLE IF NOT EXISTS job(id TEXT PRIMARY KEY,p TEXT,c TEXT,root TEXT,who TEXT,request TEXT,artifact TEXT,state TEXT,created INTEGER,
 gen INTEGER DEFAULT 0,deadline INTEGER DEFAULT 0,session TEXT DEFAULT '',report TEXT DEFAULT '',result TEXT DEFAULT '',service TEXT,origin TEXT,attempt TEXT DEFAULT '',finished INTEGER);
CREATE INDEX IF NOT EXISTS by_state ON job(p,state);
CREATE TABLE IF NOT EXISTS judgment(id TEXT PRIMARY KEY,p TEXT,job TEXT,artifact TEXT,verdict TEXT,reason TEXT,created INTEGER);
CREATE TABLE IF NOT EXISTS schedule(id TEXT PRIMARY KEY,p TEXT,c TEXT,who TEXT,request TEXT,artifact TEXT,expr TEXT,zone TEXT,enabled INTEGER,due INTEGER,last INTEGER,status TEXT);
CREATE TABLE IF NOT EXISTS note(id TEXT,p TEXT,title TEXT,body TEXT,source TEXT,who TEXT,version INTEGER,created INTEGER,PRIMARY KEY(id,version));
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,p TEXT,who TEXT,session TEXT,action TEXT,subject TEXT,created INTEGER);
CREATE TABLE IF NOT EXISTS replay(p TEXT,actor TEXT,nonce TEXT,signature TEXT,response TEXT,PRIMARY KEY(p,actor,nonce));

CREATE TABLE IF NOT EXISTS branch(job TEXT PRIMARY KEY,parent TEXT,mode TEXT,hints INTEGER DEFAULT 1,allow_fork INTEGER DEFAULT 0,context TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS budget(id INTEGER PRIMARY KEY,limit_day INTEGER DEFAULT 30);
INSERT OR IGNORE INTO budget(id) VALUES (1);
CREATE TABLE IF NOT EXISTS calls(id INTEGER PRIMARY KEY,job TEXT,created INTEGER);

CREATE TABLE IF NOT EXISTS delegation(id TEXT PRIMARY KEY,p TEXT,job TEXT,model TEXT,task TEXT,status TEXT,created INTEGER);

CREATE TABLE IF NOT EXISTS guest_default(p TEXT PRIMARY KEY,service TEXT);

CREATE TABLE IF NOT EXISTS memory(p TEXT,who TEXT,body TEXT,PRIMARY KEY(p,who));

CREATE TABLE IF NOT EXISTS receipt(job TEXT PRIMARY KEY,msg TEXT UNIQUE);

CREATE TABLE IF NOT EXISTS approval(id TEXT PRIMARY KEY,p TEXT,job TEXT UNIQUE,who TEXT,root TEXT,question TEXT,proposal TEXT,resume TEXT,state TEXT,reason TEXT DEFAULT '',created INTEGER,followup TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS referral(job TEXT PRIMARY KEY,parent TEXT,unique(parent,job));

CREATE TABLE IF NOT EXISTS rate_config(id INTEGER PRIMARY KEY,capacity INTEGER,seconds INTEGER);
INSERT OR IGNORE INTO rate_config VALUES(1,12,600);
CREATE TABLE IF NOT EXISTS dispatch(created INTEGER);
CREATE INDEX IF NOT EXISTS dispatch_time ON dispatch(created);

CREATE TABLE IF NOT EXISTS startup(id INTEGER PRIMARY KEY,current_mode INTEGER,default_mode INTEGER);
INSERT OR IGNORE INTO startup VALUES (1,0,0);

CREATE TABLE IF NOT EXISTS archive(root TEXT PRIMARY KEY,p TEXT,object_key TEXT,checksum TEXT,created INTEGER,size INTEGER);
CREATE TABLE IF NOT EXISTS warmed(root TEXT PRIMARY KEY,until INTEGER);
CREATE INDEX IF NOT EXISTS thread_replies ON message(parent,created);
CREATE INDEX IF NOT EXISTS thread_jobs ON job(root,state);
CREATE INDEX IF NOT EXISTS thread_decisions ON approval(root,state);

CREATE TABLE IF NOT EXISTS github_repo(p TEXT PRIMARY KEY,repo TEXT,repo_id TEXT,private INTEGER);
CREATE TABLE IF NOT EXISTS github_work(job TEXT PRIMARY KEY,p TEXT,repo TEXT,base TEXT,default_branch TEXT,path TEXT,title TEXT,tree TEXT,mode TEXT,created INTEGER,sha TEXT DEFAULT '',pr INTEGER,authors TEXT DEFAULT '[]');

CREATE TABLE IF NOT EXISTS experience(p TEXT,who TEXT,job TEXT,topic TEXT,body TEXT,created INTEGER,PRIMARY KEY(p,who,job),UNIQUE(p,who,topic));
CREATE TABLE IF NOT EXISTS briefing(p TEXT PRIMARY KEY,body TEXT);
CREATE TABLE IF NOT EXISTS gitlog(p TEXT,repo TEXT,sha TEXT,subject TEXT,created INTEGER,PRIMARY KEY(p,sha));

CREATE TABLE IF NOT EXISTS citation(src TEXT,dst TEXT,PRIMARY KEY(src,dst));
CREATE INDEX IF NOT EXISTS cited_by ON citation(dst,src);
CREATE VIEW IF NOT EXISTS evidence AS
 SELECT p,'message' kind,id,0 version,c,who,author title,body,created,coalesce(nullif(parent,''),id) root FROM message
 UNION ALL SELECT p,'note',id,version,'',who,title,body,created,'' FROM note
 UNION ALL SELECT p,'job',id,0,c,who,artifact,request||char(10)||result,coalesce(finished,created),root FROM job
 UNION ALL SELECT x.p,'judgment',x.id,0,j.c,'owner',x.artifact||' · '||x.verdict,x.reason,x.created,j.root FROM judgment x JOIN job j ON j.id=x.job AND j.p=x.p
 UNION ALL SELECT a.p,'approval',a.id,0,j.c,a.who,a.state||' · '||a.question,a.proposal||char(10)||a.reason||char(10)||a.resume,a.created,a.root FROM approval a JOIN job j ON j.id=a.job AND j.p=a.p
 UNION ALL SELECT p,'asset',id,0,'','owner',name,sha,created,'' FROM asset
 UNION ALL SELECT w.p,'commit',w.job,0,j.c,j.who,w.title,w.repo||' '||w.path||' '||w.sha||' #'||w.pr,w.created,j.root FROM github_work w JOIN job j ON j.id=w.job AND j.p=w.p WHERE w.sha!=''
 UNION ALL SELECT p,'commit',sha,0,'','',subject,repo||' '||sha,created,'' FROM gitlog;
INSERT OR IGNORE INTO citation SELECT n.p||'/note/'||n.id||'/'||n.version,n.p||'/message/'||m.id||'/0' FROM note n JOIN message m ON n.source=m.id AND n.p=m.p;

CREATE TABLE IF NOT EXISTS autonomy(p TEXT PRIMARY KEY,enabled INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS research_schedule(id TEXT PRIMARY KEY,p TEXT,who TEXT);

CREATE TABLE IF NOT EXISTS mother(
 p TEXT PRIMARY KEY,c TEXT,enabled INTEGER DEFAULT 0,minutes INTEGER DEFAULT 15,
 fanout INTEGER DEFAULT 2,cap INTEGER DEFAULT 12,goal TEXT DEFAULT '',due INTEGER DEFAULT 0,
 checked INTEGER DEFAULT 0,stamp TEXT DEFAULT '',ticket TEXT DEFAULT '',deadline INTEGER DEFAULT 0,
 status TEXT DEFAULT '停止中',force INTEGER DEFAULT 0,dev TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS mother_run(id TEXT PRIMARY KEY,p TEXT,created INTEGER,status TEXT,body TEXT DEFAULT '',sha TEXT DEFAULT '',pr INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS mother_recent ON mother_run(p,created);
CREATE INDEX IF NOT EXISTS call_time ON calls(created);

CREATE TABLE IF NOT EXISTS quests(id TEXT PRIMARY KEY,p TEXT,c TEXT,who TEXT,title TEXT,body TEXT,criteria TEXT,novelty TEXT,prior TEXT,sources TEXT,state TEXT,created INTEGER);
CREATE TABLE IF NOT EXISTS participants(p TEXT,quest TEXT,who TEXT,created INTEGER,PRIMARY KEY(quest,who));
CREATE TABLE IF NOT EXISTS reviews(id TEXT PRIMARY KEY,p TEXT,quest TEXT,note TEXT,version INTEGER,who TEXT,kind TEXT,body TEXT,method TEXT,outcome TEXT,sources TEXT,created INTEGER,answered INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS review_note ON reviews(p,quest,note,version);
CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY,p TEXT,quest TEXT,who TEXT,kind TEXT,body TEXT,sources TEXT,created INTEGER,note TEXT,version INTEGER);
CREATE TABLE IF NOT EXISTS quality(p TEXT,note TEXT,version INTEGER,quest TEXT,status TEXT,confidence INTEGER,evidence TEXT,novelty TEXT,prior TEXT,sources TEXT,reason TEXT,PRIMARY KEY(note,version));

CREATE TABLE IF NOT EXISTS research_access(p TEXT PRIMARY KEY, web INTEGER NOT NULL, workspace INTEGER NOT NULL, public_repo TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS mother_follow(p TEXT PRIMARY KEY);

CREATE TABLE IF NOT EXISTS mother_side(
 id TEXT PRIMARY KEY,p TEXT,c TEXT,parent TEXT,request TEXT,pr INTEGER,sha TEXT,
 base TEXT,state TEXT,deadline INTEGER);
CREATE INDEX IF NOT EXISTS mother_side_state ON mother_side(state,p);
