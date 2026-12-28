import sys, json, hashlib, os, subprocess
from pathlib import Path
if sys.version_info[:2] < (3,10) or sys.version_info.major != 3:
    sys.exit('Use Python 3.10+')
root=Path(__file__).resolve().parent
full=sys.version_info[:2]==(3,12) and (root/'knowledge/integration.py').is_file() and '--lite' not in sys.argv
if full and sys.argv[1]=='__discover__':
    sys.argv[1]=''
if full:
    sys.path.insert(0,str(root/'knowledge'))
    from hostscan import scan
    candidates,_=scan(Path(sys.argv[1] or os.getenv('UGII_BASE_DIR') or '.'))
    for item in candidates:
        print(item,flush=True)
    if sys.argv[1]:
        candidates=[i for i in candidates if Path(i['root'])==Path(sys.argv[1]).resolve()]
    if len(candidates)!=1:
        sys.exit('Select one local NX installation with -NX')
    chosen=candidates[0]
    nx=Path(chosen['root'])
else:
    nx=Path(sys.argv[1]).resolve()
if not (nx/'NXBIN/ugraf.exe').is_file():
    sys.exit('Missing NX executable')
build=chosen['build'] if full else sys.argv[2]
key='nx-'+hashlib.sha256(str(nx).lower().encode()).hexdigest()[:16]+'-'+build
if full:
    key=chosen['installation_id']
home=root/'.local'/(key+'-'+build if full else key+'-lite')
for n in ('index','jobs'):
    (home/n).mkdir(parents=True,exist_ok=True)
env=dict(UGII_BASE_DIR=str(nx),NXAK_BUILD=build,NXAK_INSTALLATION_ID=key,
         NXAK_KNOWLEDGE_HOME=str(home/'index'),NX_MCP_WORKSPACE=str(home/'jobs'),
         NX_MCP_ENABLE_SCRIPT_EXECUTION='0',NX_MCP_BACKEND='python',PYTHONUTF8='1')
env.update(NXAK_ROOT=str(nx),NXAK_TEST_HOME=str(home))
if full and '--skip-index' not in sys.argv:
    if not chosen['xml_available'] and not chosen['headers_available']:
        print('NXOpen documentation missing. Runtime setup only.')
    elif '--refresh' in sys.argv or not (home/'index/knowledge.sqlite3').exists():
        subprocess.run([sys.executable,'-B',str(root/'knowledge/build_index.py')],env={**os.environ,**env},check=True)
servers={}
toml=''
q=lambda x:json.dumps(x,ensure_ascii=False)
for name,args in [('nx_api',['-B',str(root/('knowledge/integration.py' if full else 'src/api_service.py'))]),('nx_runtime',['-B',str(root/'agent.py'),'serve'])]:
    servers[name]=dict(command=sys.executable,args=args,env=env)
    toml+=f'[mcp_servers.{name}]\ncommand = {q(sys.executable)}\nargs = {q(args)}\nstartup_timeout_sec = 60\ntool_timeout_sec = 240\n[mcp_servers.{name}.env]\n'
    toml+=''.join(f'{k} = {q(v)}\n' for k,v in env.items())
(home/'codex.toml').write_text(toml,'utf8')
for client in ('cursor','claude','workbuddy'):
    (home/(client+'.json')).write_text(json.dumps(dict(mcpServers=servers),ensure_ascii=False,indent=2),'utf8')
print(home)
