"""Streamlit demonstration of safe hospital document reference search and handoffs."""
import json
from pathlib import Path
import pandas as pd,streamlit as st,plotly.express as px
from rag import BASE,DATA,OUT,EXTRA,RAG,Session,DEPTS,UNKNOWN,allowed,loadlog,validate_pdf,delete_extra,feedback
st.set_page_config(page_title='Hospital Policy Assistant',layout='wide',initial_sidebar_state='expanded')
st.sidebar.title('Hospital Policy')
st.sidebar.caption('GENAI-AGENT-007')
role=st.sidebar.selectbox('Role (demo)',['Staff','Compliance Officer','Admin'])
st.sidebar.warning('Demonstration role selector, not production authentication.')
st.title('Hospital Policy Assistant')
st.warning('For informational purposes only. Fictional document references; no medical or legal advice. Do not enter patient or private staff data.')
if st.session_state.get('active_role')!=role:
 st.session_state.active_role=role;st.session_state.messages=[];st.session_state.session=Session(role);st.session_state.feedback_ids=set()
@st.cache_resource
def get_rag(mode,signature):return RAG(mode)
def signature():return tuple((p.name,p.stat().st_mtime_ns) for p in sorted(EXTRA.glob('*.pdf')))
if allowed(role,'chat'):
 department=st.sidebar.selectbox('Department',DEPTS)
 mode=st.sidebar.radio('Answer mode',['Offline evidence','OpenAI (API key required)'])
 if st.sidebar.button('Clear conversation'):
  st.session_state.messages=[];st.session_state.session=Session(role);st.session_state.feedback_ids=set();st.rerun()
 st.caption('Staff chat | Exact record verification | Page citations | Escalation on missing or sensitive evidence')
 try:rag=get_rag('offline' if mode=='Offline evidence' else 'openai',signature())
 except Exception as e:st.error('Unable to initialize retrieval. Check API key, internet, or database availability. '+str(e));st.stop()
 st.subheader('Ask a document reference question')
 examples=['What is the hand hygiene handbook owner?','Which page?','Report a possible privacy breach.']
 def ask(q):
  if not q.strip():st.warning('Enter a question first.');return
  with st.spinner('Finding verified document evidence…'):
   z=rag.answer(q,department,role,st.session_state.session)
  st.session_state.messages.append((q,z))
 cols=st.columns(3)
 for i,q in enumerate(examples):
  if cols[i].button(q,use_container_width=True):ask(q)
 q=st.chat_input('Ask about a fictional policy record')
 if q:ask(q)
 if not st.session_state.messages:st.info('Choose a sample question or ask for a fictional document owner, form reference or catalogue.')
 for i,(q,z) in enumerate(st.session_state.messages):
  with st.chat_message('user'):st.write(q)
  with st.chat_message('assistant'):
   if z['escalated']:
    st.warning('I_DONT_KNOW — escalated for compliance officer review')
    st.markdown('**Handoff queued locally** (no external message sent).')
    st.text(z['summary']);st.caption(f"Reference {z['query_id']} • {z['reason']}")
   else:st.write(z['answer'])
   with st.expander('Citations and retrieval evidence'):
    for e in z['evidence']:st.markdown(f"**{e['source']} — Page {e['page']}**");st.code(f"{e['topic']}: {e['record']}",language=None)
    if z['retrieved']:st.dataframe(pd.DataFrame(z['retrieved'])[['source','page','section','similarity']],hide_index=True,use_container_width=True)
    else:st.caption('No candidate evidence returned.')
    st.caption(f"Response {z['elapsed_ms']:.2f} ms | Heuristic confidence {z['confidence']:.2f} | {z['mode']}")
   fc1,fc2,fc3=st.columns([1,1,7])
   for button,label,value in [(fc1,'👍 Helpful','up'),(fc2,'👎 Not helpful','down')]:
    if button.button(label,key=f'{z["query_id"]}-{value}',disabled=z['query_id'] in st.session_state.feedback_ids):
     feedback(z['query_id'],value,role);st.session_state.feedback_ids.add(z['query_id']);st.rerun()
   if z['query_id'] in st.session_state.feedback_ids:fc3.caption('Feedback saved.')
elif allowed(role,'escalations'):
 st.subheader('Compliance officer queue')
 st.caption('Local simulated handoffs. No email, ticketing or real clinical/legal workflow is connected.')
 e=loadlog('escalation_log.csv',role)
 if e.empty:st.info('No pending escalations.')
 else:
  a,b=st.columns(2);a.metric('Pending human review',len(e));b.metric('Sensitive or unsafe',int(e.reason.isin(['Sensitive compliance keyword','Unsafe or clinical/legal request']).sum()))
  st.dataframe(e[['query_id','department','reason','status']],hide_index=True,use_container_width=True,height=255)
  chosen=st.selectbox('Handoff reference',e.query_id.tolist(),index=len(e)-1)
  row=e[e.query_id==chosen].iloc[0];st.markdown(f"**{row.department} — {row.status}**");st.write(row['query']);st.text(row['summary'])
elif allowed(role,'analytics'):
 st.caption('Admin role | Analytics and fictional document management')
 a,b,c=st.tabs(['Admin dashboard','Document management','Executed evaluation'])
 with a:
  st.subheader('Query and escalation analytics')
  d=loadlog('audit_log.csv',role);fb=loadlog('feedback_log.csv',role)
  if d.empty:st.info('No queries logged yet.')
  else:
   p,q,r,s=st.columns(4);p.metric('Query volume',len(d));q.metric('Containment rate',f'{(d.status=="answered").mean():.1%}');r.metric('Escalations',int((d.status=='escalated').sum()));s.metric('Mean response',f'{d.elapsed_ms.mean():.2f} ms')
   st.caption('Containment denominator includes all logged interactions; simulated handoffs are not resolved by AI.')
   cc,dd=st.columns(2)
   with cc:
    counts=d.department.value_counts().rename_axis('Department').reset_index(name='Queries');st.plotly_chart(px.bar(counts,x='Department',y='Queries',title='Query volume by department',color_discrete_sequence=['#247c81']).update_layout(height=265,margin=dict(t=50,b=30,l=15,r=15)),use_container_width=True)
   with dd:
    reason=d.loc[d.status=='escalated','reason'].value_counts().rename_axis('Reason').reset_index(name='Count');st.plotly_chart(px.bar(reason,y='Reason',x='Count',orientation='h',title='Escalation reasons',color_discrete_sequence=['#22556d']).update_layout(height=265,margin=dict(t=50,b=30,l=15,r=15)),use_container_width=True)
   ca,cb=st.columns(2)
   with ca:
    st.subheader('Top unanswered questions');st.dataframe(d.loc[d.status=='escalated','query'].value_counts().head(5).rename_axis('Question').reset_index(name='Count'),hide_index=True,use_container_width=True,height=215)
   with cb:
    st.subheader('Top searched questions');st.dataframe(d['query'].value_counts().head(5).rename_axis('Question').reset_index(name='Count'),hide_index=True,use_container_width=True,height=215)
   st.caption(f'Feedback records: {len(fb)}')
 with b:
  st.subheader('Fictional document management')
  manifest=pd.read_csv(DATA/'document_manifest.csv');st.dataframe(manifest[['source','department','pages']],hide_index=True,use_container_width=True)
  extras=sorted(EXTRA.glob('*.pdf'));st.caption(f'Supplemental PDFs: {len(extras)}')
  st.info('Only fictional structured reference PDFs accepted. Each page needs the fictional marker and Topic / Aliases / Record lines. No patient data or real clinical/legal instructions.')
  up=st.file_uploader('Upload fictional PDF',type=['pdf'])
  confirm=st.checkbox('I confirm this document contains fictional administrative references only.')
  if st.button('Add specimen to corpus',disabled=not (up and confirm)):
   try:validate_pdf(up.getvalue(),up.name,role,confirm);get_rag.clear();st.success('File accepted; index rebuilds at next chat launch.')
   except Exception as e:st.error(str(e))
  if extras:
   removal=st.selectbox('Remove supplemental specimen',[p.name for p in extras])
   if st.button('Remove selected specimen'):
    try:delete_extra(removal,role);get_rag.clear();st.rerun()
    except Exception as e:st.error(str(e))
 with c:
  st.subheader('Fixed 50-query offline evaluation')
  mpath=OUT/'metrics.json'
  if mpath.exists():
   m=json.loads(mpath.read_text());x,y,z,w=st.columns(4);x.metric('Grounded accuracy',f'{m["grounded_accuracy"]:.1%}');y.metric('Citation correctness',f'{m["citation_correctness"]:.1%}');z.metric('Escalation accuracy',f'{m["escalation_accuracy"]:.1%}');w.metric('Containment',f'{m["containment_rate"]:.1%}')
   st.warning('Containment target 70% cannot be met on the required split when all 20 unsupported/sensitive cases correctly escalate.')
   st.image(str(OUT/'containment.png'),width=640)
   st.dataframe(pd.read_csv(OUT/'evaluation_results.csv')[['id','category','question','actual_answer','escalated']],hide_index=True,use_container_width=True)
  else:st.info('Run python evaluate.py to produce the offline evaluation.')
