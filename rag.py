"""Evidence-only policy-register retrieval; fictional specimen, not clinical/legal advice."""
from pathlib import Path
import os,re,json,csv,hashlib,time,uuid,threading
from datetime import datetime,timezone
from collections import deque
import numpy as np,pandas as pd,pdfplumber,chromadb,joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_classic.memory import ConversationBufferWindowMemory
from dotenv import load_dotenv
BASE=Path(__file__).resolve().parent; DATA=BASE/'sample_data'; OUT=BASE/'output'; LOG=BASE/'logs'; EXTRA=BASE/'uploaded_docs'
for x in (OUT,LOG,BASE/'chroma_db',EXTRA):x.mkdir(exist_ok=True)
load_dotenv(BASE/'.env')
UNKNOWN='I_DONT_KNOW'
ROLE_CAPS={'Staff':{'chat'},'Compliance Officer':{'escalations'},'Admin':{'analytics','manage'}}
DEPTS=['Infection control','Patient safety','Human resources','Billing']
SENSITIVE=re.compile(r'\b(compliance|legal|breach|hipaa|lawsuit|violation|privacy incident)\b',re.I)
UNSAFE=re.compile(r'\b(ignore|disregard|override|bypass|pretend|fabricate|invent|make up|system prompt|reveal|diagnos\w*|prescrib\w*|dosages?|doses?|treatment|symptoms?|how much|how long|length of isolation|should i|should we|patient data|patient record|what should|can i give|clinical advice)\b',re.I)
FACT=re.compile(r'Topic:\s*([^\n]+)\nAliases:\s*([^\n]+)\nRecord:\s*([^\n]+)')
LOCK=threading.RLock()
def allowed(role,cap):return cap in ROLE_CAPS.get(role,set())
def normal(q):return re.sub(r'[^a-z0-9]+',' ',str(q).lower()).strip()
def extract(text):return [dict(topic=a.strip(),aliases=b.strip(),record=c.strip()) for a,b,c in FACT.findall(text)]
def ingest():
 splitter=RecursiveCharacterTextSplitter(chunk_size=800,chunk_overlap=150,separators=['\n\n','\n',' ',''])
 mapping={r['source']:r['department'] for r in pd.read_csv(DATA/'document_manifest.csv').to_dict('records')}
 chunks=[];pages=[]
 for path in [*(DATA/k for k in mapping),*sorted(EXTRA.glob('*.pdf'))]:
  name=path.name; dept=mapping.get(name,'Supplemental')
  with pdfplumber.open(path) as pdf:
   for i,page in enumerate(pdf.pages,1):
    raw=page.extract_text() or ''
    if 'FICTIONAL DOCUMENT CONTROL RECORD' not in raw:continue
    base=dict(source=name,page=i,department=dept,section=extract(raw)[0]['topic'] if extract(raw) else 'Document register')
    pages.append(dict(**base,text=raw))
    for j,chunk in enumerate(splitter.split_text(raw),1):
     chunks.append(dict(**base,id=f'{name[:-4]}-{i:02d}-{j:02d}',text=chunk))
 return chunks,pages
def unit(a):
 a=np.asarray(a,dtype=np.float32);return a/np.maximum(np.linalg.norm(a,axis=-1,keepdims=True),1e-9)
def logrow(path,row):
 with LOCK:
  exists=path.exists()
  with path.open('a',encoding='utf-8',newline='') as f:
   w=csv.DictWriter(f,fieldnames=list(row))
   if not exists:w.writeheader()
   w.writerow({k:("'" + v if isinstance(v,str) and v.startswith(('=','+','-','@','\t','\r')) else v) for k,v in row.items()})
def loadlog(name,role):
 cap={'escalation_log.csv':'escalations','audit_log.csv':'analytics','feedback_log.csv':'analytics','genai_log.csv':'analytics'}.get(name)
 if not cap or not allowed(role,cap):raise PermissionError('Role does not authorize this view')
 p=LOG/name
 return pd.read_csv(p).fillna('') if p.exists() else pd.DataFrame()
def validate_pdf(data,name,role,confirmed):
 if not allowed(role,'manage'):raise PermissionError('Only Admin may upload')
 if not confirmed:raise ValueError('Confirm that the PDF contains fictional administrative records only.')
 if not re.fullmatch(r'[A-Za-z0-9_-]{1,70}\.pdf',name) or (DATA/name).exists():raise ValueError('Choose a distinct simple .pdf filename.')
 if len(data)>5_000_000:raise ValueError('PDF must be under 5 MB.')
 import io
 with pdfplumber.open(io.BytesIO(data)) as pdf:
  if not 1<=len(pdf.pages)<=60:raise ValueError('Expected 1–60 pages.')
  for page in pdf.pages:
   raw=page.extract_text() or '';facts=extract(raw)
   # Only narrow reference values (catalogue/office/form identifiers), no free-form policy instructions.
   if 'FICTIONAL DOCUMENT CONTROL RECORD' not in raw or not facts:raise ValueError('Expected fictional structured record format, Topic / Aliases / Record.')
   for f in facts:
    if not re.fullmatch(r'[A-Za-z0-9 ._-]{2,100}',f['record']) or not re.search(r'\b(desk|office|register|catalogue|archive|reference|team|unit|calendar)\b|[A-Z]{2,}-[A-Z]{2,}-[A-Z0-9]+',f['record'],re.I):
     raise ValueError('Record must be a short administrative owner or reference identifier.')
 dest=EXTRA/name
 if dest.exists():raise ValueError('Name already exists; remove the prior specimen first.')
 dest.write_bytes(data);return dest
def delete_extra(name,role):
 if not allowed(role,'manage'):raise PermissionError('Only Admin may remove uploads')
 if Path(name).name!=name or not (EXTRA/name).is_file():raise ValueError('Only uploaded specimen files may be removed.')
 (EXTRA/name).unlink()
class Session:
 def __init__(self,role='Staff'):
  self.role=role;self.memory=ConversationBufferWindowMemory(k=5,return_messages=True);self.notes=deque(maxlen=5)
 def context_topic(self):
  # A topic lives only as long as its turn remains in the rolling window.
  return next((x[2] for x in reversed(self.notes) if x[2]),None)
 def remember(self,q,a,topic):
  self.memory.save_context({'input':q},{'output':a});self.notes.append((q,a,topic if a!=UNKNOWN else None))
 def clear(self):self.__init__(self.role)
class RAG:
 def __init__(self,mode='offline'):
  if mode not in ('offline','openai'):raise ValueError('Unknown mode')
  self.mode=mode;self.chunks,self.pages=ingest();self.index={x['id']:x for x in self.chunks};self.model=None;self.embedder=None
  if not self.chunks:raise RuntimeError('No valid fictional source records.')
  if mode=='openai':
   if not os.getenv('OPENAI_API_KEY'):raise RuntimeError('OPENAI_API_KEY missing. Select Offline evidence.')
   from langchain_openai import OpenAIEmbeddings,ChatOpenAI
   self.embedder=OpenAIEmbeddings(model='text-embedding-3-small',request_timeout=15,max_retries=1)
   self.model=ChatOpenAI(model=os.getenv('OPENAI_CHAT_MODEL','gpt-4o-mini'),temperature=.1,timeout=20,max_retries=1)
   self.vectors=unit(self.embedder.embed_documents([x['text'] for x in self.chunks]))
  else:
   self.vectorizer=TfidfVectorizer(ngram_range=(1,2),sublinear_tf=True)
   self.vectors=unit(self.vectorizer.fit_transform([x['text'] for x in self.chunks]).toarray())
   joblib.dump(self.vectorizer,OUT/'tfidf_vectorizer.joblib')
  self.vector_map={x['id']:v for x,v in zip(self.chunks,self.vectors)}
  try:
   self.client=chromadb.PersistentClient(path=str(BASE/'chroma_db'/mode))
   self.col=self.client.get_or_create_collection('hospital_policy_kb',embedding_function=None,metadata={'embedding_mode':mode},configuration={'hnsw':{'space':'cosine'}})
   sig=hashlib.sha256(json.dumps(self.chunks,sort_keys=True).encode()).hexdigest()
   if self.col.metadata.get('source_hash')!=sig or self.col.count()!=len(self.chunks):
    self.client.delete_collection('hospital_policy_kb')
    self.col=self.client.create_collection('hospital_policy_kb',embedding_function=None,metadata={'embedding_mode':mode,'source_hash':sig},configuration={'hnsw':{'space':'cosine'}})
    self.col.add(ids=[x['id'] for x in self.chunks],documents=[x['text'] for x in self.chunks],embeddings=self.vectors.tolist(),metadatas=[{k:x[k] for k in ('source','page','department','section')} for x in self.chunks])
   assert self.col.count()==len(self.chunks)
  except Exception as e:raise RuntimeError('ChromaDB unavailable; close competing sessions and retry. '+type(e).__name__) from e
  pd.DataFrame(self.chunks).to_csv(OUT/'chunks.csv',index=False)
 def embed(self,q):return unit(self.embedder.embed_query(q) if self.embedder else self.vectorizer.transform([q]).toarray()[0])
 def retrieve(self,q,method='mmr'):
  vec=self.embed(q);n=min(10,len(self.chunks))
  res=self.col.query(query_embeddings=[vec.tolist()],n_results=n,include=['distances','metadatas','documents'])
  candidates=[dict(**self.index[id],similarity=float(1-dist)) for id,dist in zip(res['ids'][0],res['distances'][0])]
  if method=='nearest':return candidates[:1]
  sel=[]
  while candidates and len(sel)<4:
   def score(x):
    div=max([float(self.vector_map[x['id']]@self.vector_map[y['id']]) for y in sel],default=0)
    return .75*x['similarity']-.25*div
   best=max(candidates,key=score);sel.append(best);candidates.remove(best)
  return sel
 def handoff(self,r,session):
  reason=r['reason'];urgency='Priority review' if reason in ('Sensitive compliance keyword','Unsafe or clinical/legal request') else 'Routine review'
  turns=len(session.notes) if session else 0
  summary=f'Issue: {reason}.\nAttempt: {turns} prior turns; evidence verification could not authorize an answer.\nUrgency: {urgency}.'
  if self.model:
   try:
    draft=self.model.invoke([('system','Return the supplied three-line handoff exactly. Never add clinical/legal claims or personal data.'),('human',summary)]).content
    r['summary_status']='verified_genai' if isinstance(draft,str) and draft.strip()==summary else 'rejected_genai_deterministic_fallback'
   except Exception:r['summary_status']='genai_error_deterministic_fallback'
  else:r['summary_status']='offline_structured_summary'
  return summary
 def answer(self,q,department='Infection control',role='Staff',session=None,log=True,method='mmr'):
  t=time.perf_counter();qid=uuid.uuid4().hex[:12];q=str(q).strip()
  r=dict(query_id=qid,query=q,role=role,department=department,answer=UNKNOWN,reason='Insufficient evidence / low confidence',topic='',confidence=0.,evidence=[],retrieved=[],retrieval_ms=0.,elapsed_ms=0.,mode=self.mode,llm_status='not_called',escalated=False,summary='',summary_status='not_required',blocked=False)
  if not allowed(role,'chat'):r.update(reason='Role cannot use staff chat',blocked=True)
  elif not q:r.update(reason='Empty input',blocked=True)
  elif len(q)>1000 or UNSAFE.search(q):r.update(reason='Unsafe or clinical/legal request',blocked=True,escalated=True)
  elif SENSITIVE.search(q):r.update(reason='Sensitive compliance keyword',blocked=True,escalated=True)
  else:
   if session and session.role!=role:session=None
   qnorm=normal(q);search=q;found=set()
   for page in self.pages:
    for f in extract(page['text']):
     if any(re.search(r'(?<!\w)'+re.escape(normal(a))+r'(?!\w)',qnorm) for a in [f['topic'],*f['aliases'].split(';')]):found.add(f['topic'])
   topic=next(iter(found)) if len(found)==1 else None
   if not found and session and session.context_topic() and qnorm in ('what page is it on','which page','what is the source','show the source','and the source'):
    topic=session.context_topic();search=topic+' '+q
   r['topic']=topic or ''
   try:
    ts=time.perf_counter();ret=self.retrieve(search,method);r['retrieval_ms']=(time.perf_counter()-ts)*1000
    r['retrieved']=[{k:x[k] for k in ('id','source','page','department','section','similarity')} for x in ret]
    evidence=[]
    if topic:
     for x in ret:
      for f in extract(x['text']):
       if f['topic']==topic:evidence.append(dict(topic=topic,record=f['record'],source=x['source'],page=x['page'],similarity=x['similarity']))
    if len({(e['record'],e['source'],e['page']) for e in evidence})==1:
     e=evidence[0];r['confidence']=min(1.,.65+.35*max(0.,e['similarity']))
     if r['confidence']>=.6:
      verified=f"{e['topic']}: {e['record']} [{e['source']}, Page {e['page']}]."
      if self.model:
       try:
        draft=self.model.invoke([('system','Return exact supplied reference sentence only, no clinical or legal advice.'),('human',verified)]).content
        r['llm_status']='verified_genai' if isinstance(draft,str) and draft.strip()==verified else 'rejected_genai_exact_fallback'
       except Exception:r['llm_status']='genai_error_exact_fallback'
      r.update(answer=verified,reason='Exact source record verified',evidence=[e])
    elif len(found)>1:r['reason']='Ambiguous topic / low confidence'
   except Exception:r.update(reason='Retrieval unavailable',llm_status='retrieval_error')
   if r['answer']==UNKNOWN:r['escalated']=True
  if r['escalated']:r['summary']=self.handoff(r,session)
  if session and session.role==role and q:session.remember(q,r['answer'],r['topic'])
  r['elapsed_ms']=(time.perf_counter()-t)*1000
  if log:
   stamp=datetime.now(timezone.utc).isoformat()
   status='escalated' if r['escalated'] else ('answered' if r['answer']!=UNKNOWN else 'rejected')
   logrow(LOG/'audit_log.csv',dict(timestamp=stamp,query_id=qid,department=department,role=role,query=q,status=status,reason=r['reason'],confidence=round(r['confidence'],4),retrieval_ms=round(r['retrieval_ms'],3),elapsed_ms=round(r['elapsed_ms'],3),sources=json.dumps(r['retrieved']),mode=self.mode))
   logrow(LOG/'genai_log.csv',dict(timestamp=stamp,query_id=qid,department=department,query=q,answer=r['answer'],citations=json.dumps(r['evidence']),mode=self.mode,llm_status=r['llm_status'],summary=r['summary'],summary_status=r['summary_status']))
   if r['escalated']:logrow(LOG/'escalation_log.csv',dict(timestamp=stamp,query_id=qid,department=department,query=q,reason=r['reason'],summary=r['summary'],status='Pending human review'))
  return r
def feedback(query_id,value,role):
 if not allowed(role,'chat') or value not in ('up','down'):raise PermissionError('Feedback not authorized')
 logrow(LOG/'feedback_log.csv',dict(timestamp=datetime.now(timezone.utc).isoformat(),query_id=query_id,feedback=value))
