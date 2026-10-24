"""Check the explicit investigation input and fresh execution contract."""
import ast
import asyncio
from pathlib import Path
from types import SimpleNamespace

class StructuredTool:
    @staticmethod
    def from_function(**kwargs):
        return SimpleNamespace(**kwargs)

async def check():
    calls = []
    async def run_flow(**kwargs):
        calls.append(kwargs)
        value = kwargs['inputs'][0]['input_value']
        return [SimpleNamespace(outputs=[SimpleNamespace(component_id='ChatOutput-AMuZ7', results={'message':SimpleNamespace(get_text=lambda:value)})])]
    source = ast.parse((Path(__file__).parent / "components" / "scoped_run_flow.py").read_text())
    cls = next(n for n in source.body if isinstance(n,ast.ClassDef))
    method = next(n for n in cls.body if isinstance(n,ast.AsyncFunctionDef) and n.name=='_get_tools')
    module = ast.Module(body=[ast.ClassDef(name='UnderTest',bases=[],keywords=[],body=[method],decorator_list=[])],type_ignores=[])
    ns = {'StructuredTool':StructuredTool,'run_flow':run_flow}
    exec(compile(ast.fix_missing_locations(module),'<handoff>','exec'),ns)
    instance = ns['UnderTest']()
    instance.flow_name_selected='Investigation'; instance.flow_id_selected='subflow'; instance.user_id='owner'; instance.session_id='test'
    async def get_graph(**kwargs):
        return SimpleNamespace(vertices=[SimpleNamespace(id='ChatInput-jprET',update_raw_params=lambda *args,**kwargs:None)])
    instance.get_graph=get_graph
    tool=(await instance._get_tools())[0]
    assert tool.tags == ['JAI-SQL-Investigation-Subflow_tool']
    assert await tool.coroutine('First question') == 'First question'
    assert await tool.coroutine('Different question') == 'Different question'
    assert len(calls)==2 and calls[0]['graph'] is not calls[1]['graph']
    instance.request_scope = 'Assess Chicago Flagship Showroom for 2026-10-05 through 2026-10-11.'
    scoped = await tool.coroutine('Retrieve appointment conversion for Chicago Flagship only.')
    assert 'ORIGINAL BUSINESS REQUEST' in scoped
    assert 'Chicago Flagship Showroom' in scoped
    assert 'SPECIFIC FOLLOW-UP EVIDENCE GAP' in scoped
    assert calls[-1]['inputs'][0]['input_value'] == scoped
    import json
    payload = {"status":"SUCCESS","executed_query":"SELECT * FROM appointments WHERE showroom_name = 'Chicago Flagship'","columns":["appointments"],"rows":[],"truncated":False}
    async def tool_result_flow(**kwargs):
        value=SimpleNamespace(get_text=lambda:'Misleading model narrative',content_blocks=[{"contents":[{"type":"tool_use","name":"run_sql_query","output":{"content":json.dumps(payload)},"error":None}]}])
        return [SimpleNamespace(outputs=[SimpleNamespace(component_id='ChatOutput-AMuZ7',results={'message':value})])]
    ns['run_flow']=tool_result_flow
    mismatch=json.loads(await tool.coroutine('Retrieve appointments for Chicago Flagship'))
    assert mismatch['status']=='EVIDENCE_SCOPE_MISMATCH'
    assert mismatch['requested_entity']=='Chicago Flagship Showroom'
    payload['executed_query']="SELECT * FROM appointments WHERE showroom_name = 'Chicago Flagship Showroom'"
    payload['rows']=[{'appointments':19}]
    checked=await tool.coroutine('Retrieve appointments')
    assert '19' in checked and 'Misleading model narrative' not in checked
    try:
        await tool.coroutine('  ')
    except ValueError:
        pass
    else:
        raise AssertionError('Empty questions must fail')
    print('PASS: required question, correct input target, fresh graph per call, current output, metadata tag')
asyncio.run(check())
