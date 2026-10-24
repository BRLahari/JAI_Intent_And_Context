import asyncio
import importlib.util,json,sys
from pathlib import Path
from lfx.schema.message import Message
spec=importlib.util.spec_from_file_location('jai_formatter', str(Path(__file__).parent / "components" / "visualization_formatter.py"))
module=importlib.util.module_from_spec(spec);sys.modules[spec.name]=module;spec.loader.exec_module(module);Formatter=module.JAIVisualizationFormatter

def evidence(**overrides):
 value={'status':'SUCCESS','executed_query':'SELECT business_date, completed_orders, total_orders FROM results','columns':['business_date','completed_orders','total_orders'],'rows':[{'business_date':'2026-10-05','completed_orders':6,'total_orders':'40'},{'business_date':'2026-10-06','completed_orders':5,'total_orders':'40'}],'truncated':False}
 value.update(overrides);return json.dumps(value)

def test_exact_rows_and_summary_are_referenced():
 data=Formatter._presentation(evidence(),'Show daily orders line chart')
 assert data['datasets'][0]['rows'][0]['completed_orders']==6
 assert data['datasets'][1]['rows']==[{'total_orders':'40'}]
 assert data['charts'][0]['type']=='line'
 assert data['kpis'][0]['dataset']=='summary'

def test_failed_empty_and_invalid_evidence_do_not_invent_chart():
 assert Formatter._presentation(evidence(status='ERROR'),'chart') is None
 assert Formatter._presentation(evidence(rows=[]),'chart') is None
 assert Formatter._presentation('Unverified claim: 40 orders','chart') is None

def test_partial_sources_keep_warning_and_do_not_make_total_card():
 data=Formatter._presentation(evidence(truncated=True),'chart')
 assert data['datasets'][0]['truncated'] is True
 assert data['kpis']==[]

def test_component_replaces_model_chart_preserving_prose():
 c=Formatter();c.set(answer=Message(text='Supported answer\n```jai-visualization\n{}\n```'),evidence=Message(text=evidence()),question=Message(text='Daily orders'))
 result=asyncio.run(c.format_answer()).text
 assert result.startswith('Supported answer')
 assert result.count('```jai-visualization')==1
 assert '"summary"' in result

def test_bar_and_null_values():
 value=json.loads(evidence());value['columns']=['showroom','orders'];value['rows']=[{'showroom':'A','orders':'12.50'},{'showroom':'B','orders':None}]
 data=Formatter._presentation(json.dumps(value),'Compare showrooms with a bar chart')
 assert data['charts'][0]['type']=='bar'
 assert data['datasets'][0]['rows'][0]['orders']=='12.50'
 assert data['datasets'][0]['rows'][1]['orders'] is None

def test_grouped_total_metric_and_constant_anchor_are_not_misread():
 value={'status':'SUCCESS','executed_query':'SELECT period, anchor_date, total_orders FROM periods','columns':['period','anchor_date','total_orders'],'rows':[{'period':'last_week','anchor_date':'2026-10-15','total_orders':40},{'period':'previous_week','anchor_date':'2026-10-15','total_orders':48}],'truncated':False}
 data=Formatter._presentation(json.dumps(value),'Compare weeks')
 assert data['charts'][0]['x']=='period'
 assert data['charts'][0]['type']=='bar'
 assert data['charts'][0]['series'][0]['key']=='total_orders'
 assert data['kpis']==[]

def test_titles_do_not_echo_original_request_into_workspace_filter():
 question='Compare completed order counts across showrooms for 2026-10-05 through 2026-10-11. Show a bar chart and explain the main differences.'
 c=Formatter();c.set(answer=Message(text='Supported result.'),evidence=Message(text=evidence()),question=Message(text=question))
 answer=asyncio.run(c.format_answer()).text
 assert question not in answer
 assert question not in Formatter._presentation(evidence(),question)['datasets'][0]['title']

def test_formatter_prefers_actual_tool_rows_over_agent_paraphrase():
 msg=Message(text='The model omitted JSON.',content_blocks=[{'title':'Agent Steps','component':'agent','contents':[{'type':'tool_use','name':'run_sql_query','tool_input':{'query':'SELECT'},'duration':0,'output':{'content':evidence()},'error':None}]}])
 data=Formatter._presentation(msg,'Daily orders')
 assert data['datasets'][0]['rows'][0]['completed_orders']==6

def test_positional_rows_and_wide_comparisons_are_compatible():
 value={'status':'SUCCESS','executed_query':'SELECT showroom, orders FROM orders','columns':['showroom','orders'],'rows':[['A',40],['B',48]],'truncated':False}
 assert Formatter._presentation(json.dumps(value),'Bar chart')['datasets'][0]['rows']==[{'showroom':'A','orders':40},{'showroom':'B','orders':48}]
 value.update(columns=['anchor_date','completed_orders_last_week','completed_orders_prev_week'],rows=[{'anchor_date':'2026-10-15','completed_orders_last_week':40,'completed_orders_prev_week':48}])
 data=Formatter._presentation(json.dumps(value),'Compare weeks')
 assert data['charts'][0]['type']=='bar'
 assert [r['completed_orders'] for r in data['datasets'][0]['rows']]==[40,48]
 assert data['datasets'][-1]['id']=='source_row'

def test_message_identity_and_trusted_turn_context_are_preserved():
 from lfx.observability.workspace import workspace_observation_context
 answer=Message(text='No matching groups.',id='4a896463-ab5b-40eb-b20a-557b53fb46f7')
 c=Formatter();c.set(answer=answer,evidence=Message(text=evidence(rows=[])),question=Message(text='Count groups'))
 with workspace_observation_context(run_id='trusted-run',message_id='trusted-turn',user_id='trusted-user'):
  result=asyncio.run(c.format_answer())
 assert str(result.id)==str(answer.id)
 assert result.session_metadata['workspace_turn_id']=='trusted-turn'
 assert result.session_metadata['workspace_run_id']=='trusted-run'

def test_latest_corrected_sql_result_wins_over_earlier_zero_result():
 first=evidence(rows=[{'business_date':'2026-10-05','completed_orders':0,'total_orders':'0'},{'business_date':'2026-10-06','completed_orders':0,'total_orders':'0'}])
 outputs=[first,evidence()]
 msg=Message(text='Final summary',content_blocks=[{'title':'Agent Steps','component':'agent','contents':[{'type':'tool_use','name':'run_sql_query','tool_input':{'query':'SELECT'},'duration':0,'output':{'content':output},'error':None} for output in outputs]}])
 assert Formatter._presentation(msg,'Daily orders')['datasets'][0]['rows'][0]['completed_orders']==6
