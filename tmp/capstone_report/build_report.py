from pathlib import Path
from copy import deepcopy
from zipfile import ZipFile, ZIP_DEFLATED
import hashlib, json, re
from lxml import etree as E
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from PIL import Image, ImageDraw, ImageFont

BASE=Path(__file__).resolve().parents[2]
TMP=Path(__file__).resolve().parent
OUT=BASE/'output'/'documents'; OUT.mkdir(parents=True,exist_ok=True)
REF=Path(r'C:\Users\hrish\Downloads\Capstone_Report_Front_Pages.docx')
FINAL=OUT/'CloudPilot_AI_Capstone_Project_Report.docx'
TITLE='AI-Based Cloud Resource Prediction, Anomaly Detection and Automated Recovery'
MEMBERS=[('Shreyash Chilweri','20240802130'),('Varun Joshi','20240802079'),('Mujjafar Sayyad','20240802078'),('Varun Chaudhari','20240802121')]
W='http://schemas.openxmlformats.org/wordprocessingml/2006/main'
R='http://schemas.openxmlformats.org/officeDocument/2006/relationships'
NS={'w':W,'r':R}

def font(sz,bold=False):
    return ImageFont.truetype(str(Path('C:/Windows/Fonts')/('timesbd.ttf' if bold else 'times.ttf')),sz)
def diagram(name,kind):
    im=Image.new('RGB',(2100,1250 if kind=='architecture' else 750),'white'); dr=ImageDraw.Draw(im)
    def box(x,y,w,h,text):
        dr.rectangle((x,y,x+w,y+h),fill='#f7f7f7',outline='black',width=3)
        ls=text.split('\n'); line=49; yy=y+(h-len(ls)*line)/2
        for s in ls:
            dr.text((x+w/2,yy),s,font=font(38),fill='black',anchor='mt'); yy+=line
    def arrow(a,b,label=None):
        dr.line([a,b],fill='black',width=4)
        import math
        t=math.atan2(b[1]-a[1],b[0]-a[0]); L=21
        dr.polygon([b,(b[0]-L*math.cos(t-.45),b[1]-L*math.sin(t-.45)),(b[0]-L*math.cos(t+.45),b[1]-L*math.sin(t+.45))],fill='black')
        if label: dr.text(((a[0]+b[0])/2+12,(a[1]+b[1])/2-18),label,font=font(30),fill='black')
    if kind=='architecture':
        box(650,30,800,130,'Next.js operations dashboard\nCharts, topology, incidents and experiments')
        arrow((1050,160),(1050,245),'HTTP / SSE')
        box(650,245,800,130,'FastAPI routes and session manager\nTyped requests and session locking')
        arrow((650,310),(480,490)); arrow((1050,375),(1050,490)); arrow((1450,310),(1660,490))
        box(60,490,540,220,'VM analytics\nRandom forest CPU forecast\nXGBoost memory forecast\nCausal resource detector')
        box(740,490,620,220,'Stateful cloud simulator\nWorkload, routing and queues\nResource and latency equations\nFault and recovery states')
        box(1500,490,540,220,'SQLite evidence store\nTelemetry and predictions\nIncidents and recovery actions\nExperiment summaries')
        arrow((1050,710),(1050,815)); box(740,815,620,240,'Constrained controller\nSimulator XGBoost forecast\nSimulator Isolation Forest\nFixed / threshold / AI policies')
        dr.line([(740,915),(675,915),(675,600),(740,600)],fill='black',width=4)
        arrow((675,600),(740,600)); dr.text((60,890),'Trace-trained artifacts serve analytics only.',font=font(33),fill='black')
        dr.text((60,940),'The control loop uses simulator-trained artifacts.',font=font(33),fill='black')
        dr.text((780,1110),'Observe -> predict -> decide -> act -> verify',font=font(40,True),fill='black')
    else:
        boxes=[(20,80,460,145,'Record current telemetry\nand update incident state'),(600,80,460,145,'Predict next tick\nand score anomalies'),(1180,80,460,145,'Enumerate actions\nand enforce hard guards'),(1180,420,460,145,'Minimize objective\nand apply feasible action'),(600,420,460,145,'Advance lifecycle\nand verify actual health'),(20,420,460,145,'Resolve or retain incident\nand persist evidence')]
        for a in boxes:box(*a)
        for a,b in [((480,150),(600,150)),((1060,150),(1180,150)),((1410,225),(1410,420)),((1180,490),(1060,490)),((600,490),(480,490)),((250,420),(250,225))]:arrow(a,b)
        dr.text((1700,250),'Failed recovery\nexhausts bounded\nretries; it never\nreports success.',font=font(35),fill='black',spacing=13)
    path=TMP/f'{name}.png'; im.save(path);return path
ARCH=diagram('architecture','architecture'); FLOW=diagram('control_flow','flow')
# These crops retain measured UI content; no values or labels are changed.
im=Image.open(BASE/'docs/figures/anomaly_models_desktop.png')
im.crop((12,550,1268,756)).save(TMP/'model_confirmation_crop.png')

doc=Document()
for name,size,bold,align in [('ReportBody',12,False,WD_ALIGN_PARAGRAPH.JUSTIFY),('ReportHeading',14,True,WD_ALIGN_PARAGRAPH.LEFT),('ReportSubheading',12,True,WD_ALIGN_PARAGRAPH.LEFT),('ReportCaption',10.5,False,WD_ALIGN_PARAGRAPH.CENTER),('ReportSmall',10.5,False,WD_ALIGN_PARAGRAPH.JUSTIFY),('ReportReference',10.5,False,WD_ALIGN_PARAGRAPH.LEFT)]:
    st=doc.styles.add_style(name,WD_STYLE_TYPE.PARAGRAPH); st.font.name='Times New Roman';st.font.size=Pt(size);st.font.bold=bold;st.font.color.rgb=RGBColor(0,0,0)
    pf=st.paragraph_format;pf.alignment=align;pf.line_spacing=1.12;pf.space_after=Pt(6);pf.widow_control=True
    if 'Heading' in name or 'Subheading' in name:pf.keep_with_next=True;pf.space_before=Pt(10);pf.space_after=Pt(6)
    if name=='ReportCaption':pf.space_after=Pt(7)
    if name=='ReportReference':pf.line_spacing=1.04;pf.space_after=Pt(5)
def p(t,style='ReportBody'):
    return doc.add_paragraph(t,style)
def h(t):return p(t,'ReportHeading')
def sub(t):return p(t,'ReportSubheading')
def page():
    a=doc.add_paragraph();a.paragraph_format.space_after=Pt(0);a.paragraph_format.space_before=Pt(0);a.paragraph_format.line_spacing=Pt(1);a.add_run().add_break(WD_BREAK.PAGE)
def pic(path,w,caption):
    a=doc.add_paragraph();a.paragraph_format.alignment=WD_ALIGN_PARAGRAPH.CENTER;a.paragraph_format.space_after=Pt(3);a.paragraph_format.keep_with_next=True
    r=a.add_run();r.add_picture(str(path),width=Inches(w));
    dr=r._r.xpath('.//wp:docPr')[0];dr.set('descr',caption)
    return p(caption,'ReportCaption')
def table(headers,rows,widths,caption):
    cap=p(caption,'ReportCaption');cap.paragraph_format.keep_with_next=True
    t=doc.add_table(rows=1,cols=len(headers));t.autofit=False
    for c,w in zip(t.columns,widths):c.width=Inches(w)
    for i,row in enumerate([headers]+rows):
        cells=t.rows[0].cells if i==0 else t.add_row().cells
        trpr=cells[0]._tc.getparent().get_or_add_trPr();x=OxmlElement('w:cantSplit');trpr.append(x)
        if i==0:
            el=OxmlElement('w:tblHeader');trpr.append(el)
        for j,(c,text) in enumerate(zip(cells,row)):
            c.width=Inches(widths[j]); c.text=str(text)
            pr=c._tc.get_or_add_tcPr();v=OxmlElement('w:vAlign');v.set(qn('w:val'),'center');pr.append(v)
            mar=OxmlElement('w:tcMar')
            for side in ['top','left','bottom','right']:
                e=OxmlElement('w:'+side);e.set(qn('w:w'),'75');e.set(qn('w:type'),'dxa');mar.append(e)
            pr.append(mar)
            for par in c.paragraphs:
                par.style=doc.styles['ReportSmall'];par.paragraph_format.space_after=Pt(0);par.paragraph_format.line_spacing=1.04;par.alignment=WD_ALIGN_PARAGRAPH.LEFT if j==0 else WD_ALIGN_PARAGRAPH.CENTER
                for r in par.runs:r.bold=(i==0)
            if i==0:
                sh=OxmlElement('w:shd');sh.set(qn('w:fill'),'EDEDED');pr.append(sh)
    pr=t._tbl.tblPr; b=OxmlElement('w:tblBorders')
    for side in ['top','left','bottom','right','insideH','insideV']:
        e=OxmlElement('w:'+side);e.set(qn('w:val'),'single');e.set(qn('w:sz'),'4');e.set(qn('w:color'),'D9D9D9');b.append(e)
    pr.append(b)
    a=doc.add_paragraph();a.paragraph_format.space_after=Pt(1);a.paragraph_format.line_spacing=Pt(2)
    return t

# BODY PAGE 1
h('ABSTRACT')
p('CloudPilot AI implements a local monitoring and recovery loop that combines resource forecasting, anomaly detection and constrained infrastructure control. CPU and memory forecasts use the supplied virtual-machine telemetry, while a separate stateful simulator provides an environment in which scaling, restart and replacement change subsequent system behaviour. Random forest regression is selected for CPU and XGBoost for memory after comparison with persistence and rolling-mean baselines. Causal preprocessing, chronological target purging and disjoint virtual-machine cohorts reduce evaluation leakage.')
p('On the temporal test split, CPU and memory mean absolute errors are 0.7270 and 1.7573 percentage points. Memory MAE on the original eight-VM holdout improves from 7.1289 to 3.0496. A resource-specific causal detector raises bounded-burst recall from 40.7% to 77.6% on 30 independently reserved VMs, with a higher synthetic-negative false-positive rate. Across 54 seeded simulator runs, the predictive policy avoids traffic-spike request losses and costs 13.1% less than the threshold policy in that scenario. Recovery is verified through actual state transitions and request accounting. Real primary-VM incident accuracy remains unverified because reviewed incident annotations are absent.')
h('1  INTRODUCTION')
p('Cloud services must maintain capacity under changing demand and recover when instances fail. Reactive threshold rules are easy to inspect, but they act only after pressure becomes visible. Forecasts can anticipate the next resource level; anomaly scores can identify departures from recent behaviour. These signals become operationally useful only when actions respect capacity, budget and recovery constraints.')
p('The project connects data preparation, model selection, inference, incident handling and evaluation in an observable application. Its dashboard exposes computed telemetry, prediction timestamps, topology, action outcomes and controller comparisons. Trace-trained analytics and simulator-trained control remain separate so that success in one domain is not presented as evidence of transfer to the other.')
h('2  PROBLEM STATEMENT')
p('Design and evaluate a system that predicts short-horizon resource usage, detects unusual telemetry and chooses safe recovery actions under workload and fault changes. The system must compare against simple forecasting baselines and reactive control, preserve every request in accounting, and distinguish a proposed recovery action from a verified recovery. The supplied VM trace supports forecasting but contains no trustworthy failure-type or incident labels; therefore, incident classification cannot be claimed from that data.')

# BODY PAGE 2
page();h('3  OBJECTIVES')
for t in [
'1. Build a schema-aware preprocessing pipeline for the supplied telemetry, preserving source files and preventing temporal leakage.',
'2. Compare persistence, rolling-mean, random forest and XGBoost forecasts using chronological validation and separate unseen-VM evaluation.',
'3. Detect causal CPU and memory deviations, and evaluate sensitivity, precision and false alarms using clearly identified anomaly protocols.',
'4. Implement a stateful simulator with queues, resource pressure, faults and bounded recovery, then enforce the same safety checks for manual and automatic actions.',
'5. Compare fixed, threshold and predictive policies on identical seeded scenarios and present reproducible results through a live dashboard.'
]:p(t)
h('4  LITERATURE SURVEY / EXISTING SYSTEM')
p('Breiman [1] introduced random forests as ensembles of randomized trees. Their ability to model nonlinear relationships without feature scaling makes them a practical forecasting candidate for heterogeneous telemetry. Chen and Guestrin [2] describe XGBoost, a regularized tree-boosting system that supports sparse inputs and efficient learning. This project compares both methods against simple temporal baselines rather than assuming that a more complex model must win.')
p('Isolation Forest [3] detects unusual observations through short isolation paths under random partitioning. It is used here for the simulator and as a separate benchmark component. The deployed VM detector instead uses explicit, resource-specific deviations from causal median and interquartile-range history. This change addresses a shared threshold that previously suppressed memory bursts.')
p('The Numenta Anomaly Benchmark [4] provides labelled windows and emphasises streaming evaluation. Its labels support an independent benchmark, but cannot establish incident accuracy for unrelated VM traces. The project reports unadjusted point metrics, event-window recall and false alarms; it does not report an official NAB score.')
p('Shen, van Beek and Iosup [5] characterise business-critical cloud workloads, including Bitbrains traces. The supplied fastStorage-like corpus matches their VM count, dates and column structure, although file provenance is not independently authenticated. Autopilot [6] demonstrates resource autoscaling that combines historical usage with operational heuristics. It motivates the separation between prediction and actuation used in this implementation.')
sub('Existing system and project contribution')
p('The fixed reference policy retains the initial replica count and performs no recovery. The threshold reference policy scales after sustained observed pressure and handles eligible unhealthy servers. CloudPilot adds a next-tick forecast and an explicit action objective while retaining hard execution guards. Its contribution is a reproducible integration and measured comparison, rather than a new forecasting algorithm or a production cloud deployment.')

# BODY PAGE 3
page();h('5  PROPOSED SYSTEM')
p('CloudPilot has two coordinated paths. The offline analytics path reads mapped VM files, constructs causal features, selects models and publishes versioned inference artifacts. The online control path advances a stateful simulator, measures the completed tick, predicts the next tick and evaluates feasible actions. The dashboard retrieves snapshots over HTTP and receives updates through Server-Sent Events.')
p('VM analytics use a random forest CPU forecaster, an XGBoost memory forecaster and a causal resource anomaly detector. The controller uses its own simulator-trained XGBoost forecast and Isolation Forest. A separately stored NAB hybrid supports benchmark analysis only. Each prediction records its input time, target time, horizon and artifact version, making incompatible clocks and stale artifacts visible.')
p('At each control step, the predictive policy considers no action, scaling, restart, replacement, traffic rerouting and rollback where eligible. It minimizes an explicit combination of service-level risk, recurring resource cost, disruption and action penalties. Manual and automatic actions share replica, budget, headroom, cooldown and retry checks. Missing or incompatible simulator forecasts activate a labelled threshold fallback.')
h('6  SYSTEM REQUIREMENTS (HARDWARE & SOFTWARE)')
table(['Component','Requirement / implementation'],[
('Processor','64-bit multicore CPU; no GPU dependency'),
('Memory and storage','Practical working setup: 16 GB RAM and 10 GB free storage; more space for full trace processing'),
('Operating system','Windows 10/11, verified local workflow'),
('Backend runtime','Python 3.12; FastAPI, Uvicorn, Pydantic and SQLAlchemy'),
('Data and ML','pandas, NumPy, scikit-learn, XGBoost, PyArrow and joblib'),
('Frontend runtime','Node.js 20.19+; Next.js 15, React 19 and TypeScript'),
('Visualisation and persistence','Recharts, React Flow and SQLite'),
('Verification','pytest, Vitest and Playwright; Chromium browser')
],[1.65,5.35],'Table 1  System requirements and technology stack')
p('The hardware figures describe a practical development setup, not a measured minimum. The API runs locally on port 8000 and the dashboard on port 3000. Dataset paths, units, sampling intervals and column meanings are declared in configuration; unsupported resource tasks are disabled rather than populated with invented measurements. No public-cloud account is required.','ReportSmall')

# BODY PAGE 4
page();h('7  SYSTEM DESIGN / ARCHITECTURE / FLOWCHART')
pic(ARCH,6.8,'Figure 1  Architecture with separate VM analytics and simulator control models')
pic(FLOW,6.8,'Figure 2  Control flow from current observation to verified recovery')
p('Each simulation session owns its engine, lock and worker, so reads, settings updates and ticks observe a consistent state. SQLite stores telemetry, forecasts, incidents, recovery actions and experiment summaries. It records evidence; the running engine remains the authority for the current tick. The controller never reads future workload or fault schedules.','ReportSmall')
p('A server moves through healthy, degraded, overloaded, offline, restarting, recovering and unhealthy states. A restart is not a resolution: the incident closes only after the observed health and resource conditions pass verification. Failed retries become exhausted or unresolved instead of entering an endless recovery loop.','ReportSmall')

# BODY PAGE 5
page();h('8  METHODOLOGY / IMPLEMENTATION')
sub('8.1  Dataset inspection and causal preparation')
p('The primary corpus contains 1,250 CSV files and 11,221,800 rows with 11 fields. Despite a millisecond label in the source header, timestamps are Unix seconds and the nominal interval is 300 seconds. Inspection identifies 452,577 duplicate timestamps, irregular sampling and invalid resource values. CPU contains values above 100%; memory capacity is zero in 1,589,208 rows. These conditions are handled explicitly rather than silently interpreted as valid percentages.')
p('The loader reads the configured delimiter, schema, timestamp unit and resource units, removes invalid timestamps, keeps the last duplicate entity-time observation and sorts by VM and time. Memory percentage is derived only from valid usage and positive capacity. Training uses 120 VMs and 1,223,868 cleaned rows. Original files remain unchanged. Current values, lags, rolling summaries, growth, disk/network measurements, core count and cyclic time variables form 23 forecasting features; VM identity is excluded.')
sub('8.2  Split protocol and forecasting')
p('Each training VM is split chronologically into 70% training, 15% validation and 15% test ranges. A target is valid only at the exact future interval, and crossing targets are purged at split boundaries. Lag and rolling history require regular intermediate timestamps. Missing-input medians are fitted only on training observations. Eight original holdout VMs and 12 audit VMs remain excluded; a further 20 VMs provide independent forecast confirmation.')
p('Forecasts target one 300-second step. CPU selection uses validation MAE across persistence, a six-step rolling mean, random forest and XGBoost. The forest has 30 trees, depth 12 and minimum leaf size 10. XGBoost uses 180 trees, depth 6 and learning rate 0.08. Memory selection additionally balances temporal and three-fold disjoint-VM validation MAE, normalized to persistence. Residual candidates are compared but the selected memory model predicts the absolute level.')
sub('8.3  Causal resource anomaly detection')
p('For resource r, the detector computes d(r,t) = |x(r,t) - median(H)| / max(IQR(H)/1.349, 1). History H excludes the current and future observations, stops at a telemetry gap and requires at least 12 earlier regular observations. The maximum normalized deviation gives the alert score: s(t) = max[d(r,t)/c(r)] - 1; a positive score flags an anomaly.')
p('Validation selects 12-observation CPU history and up to 48-observation memory history, with cutoffs 13.4917 and 10.6333 robust scales. Cutoffs balance resource-level F1 across bounded raw-burst protocols under a 1% unchanged-validation alert budget. A new 30-VM cohort is reserved before final measurement and excluded from fitting and calibration. Injected bursts test controlled sensitivity; they do not create real incident ground truth.')

# BODY PAGE 6
page();h('8  METHODOLOGY / IMPLEMENTATION  continued')
sub('8.4  Stateful simulation and constrained recovery')
p('The simulator generates seeded arrivals, routes integer request counts and updates per-server queues, throughput, CPU, memory and latency. Faults include traffic spikes, CPU overload, memory leaks, crashes and forced recovery failures. Startup takes three ticks, followed by two recovery ticks at reduced capacity. The simulation tick is five seconds. Its XGBoost model is trained on 1,388 simulator rows and evaluated on 432 later rows; these results measure simulator forecasting only.')
p('The predictive policy evaluates J(a) = SLA risk(a) + resource cost(a) + disruption(a) + action penalty(a). Expected load reflects capacity changes and delayed startup credit. Local pressure remains visible when cluster-average CPU is low. These action-outcome estimates and objective weights are declared heuristics, not a learned optimal recovery policy.')
p('Execution enforces a default two-to-eight replica range, a recurring cost ceiling of 32 internal units per tick, at least one serving replica, 15% capacity headroom, cooldowns and at most two restart attempts. Removing or restarting a server first transfers queued work to peers within their capacity; unplaceable work counts as failed. A crash counts lost queued work as failures. Every completed tick checks the invariant: total arrivals = successful requests + failed requests + currently queued requests.')
sub('8.5  Backend and dashboard integration')
p('FastAPI exposes typed endpoints for datasets, model inference, infrastructure, simulation, faults, incidents, recovery and experiments. Settings are validated as a complete candidate before mutation, so rejection cannot leave a partially updated session. SQLite enables foreign keys, write-ahead logging and a busy timeout. Per-session locks serialize state changes and responses copy mutable state while locked.')
p('The eight dashboard pages provide overview, topology, predictions, self-healing control, incidents, comparison, models and settings. Operators can inject faults, inspect a server, compare controllers and follow detection, action, verification and resolution events. Model pages show candidate errors, horizon, cohort definitions and anomaly limitations. Corrupt, missing or incompatible model artifacts produce explicit unavailable or fallback states.')
sub('8.6  Benchmark protocol and reproducibility')
p('The offline NAB hybrid combines a compact prefix-trained Isolation Forest with a fixed histogram gradient boosting classifier and forward-only alert persistence. Each supervised fold excludes the scored series; the primary 39-series block also excludes eight original selection series. The union was chosen after inspecting component results, so the reported numbers are descriptive cross-validation, not a fresh holdout estimate or official NAB score.')
p('Independent scripts reload serialized models, recompute metrics and check artifact versions. Incident evaluation accepts independently reviewed incident and normal windows, excludes unknown time and rejects fitting/calibration VMs. Without those annotations it reports accuracy as unverified. The verified release passes 115 backend tests, four frontend tests, ten desktop/mobile browser tests and the production build.','ReportSmall')

# BODY PAGE 7
page();h('9  RESULTS AND SCREENSHOTS')
sub('9.1  Forecast accuracy and unseen-VM evaluation')
table(['Target / candidate','Validation MAE','Test MAE','Test RMSE','Test R²'],[
('CPU / persistence','0.6816','0.7485','4.3140','0.9374'),
('CPU / random forest selected','0.6685','0.7270','3.5845','0.9568'),
('CPU / XGBoost','0.6864','0.7347','3.4192','0.9607'),
('Memory / persistence','2.7958','2.7536','5.6349','0.7975'),
('Memory / rolling mean','2.4266','2.4057','4.9891','0.8413'),
('Memory / random forest','1.7728','1.7608','3.4881','0.9224'),
('Memory / XGBoost selected','1.7661','1.7573','3.4071','0.9260')
],[2.5,1.12,1.03,1.22,1.13],'Table 2  Forecast comparisons at the 300-second horizon; errors in percentage points')
p('Memory MAE falls from 7.1289 to 3.0496 on the original eight-VM holdout, a 57.2% reduction. On 20 independently reserved VMs it falls from 2.7593 to 2.2136. Generalisation remains imperfect: temporal-test error is lower than holdout error, and the CPU rolling mean outperforms the selected forest on the original holdout. The forest is retained because selection uses validation, not holdout outcomes. Simulator forecast MAE is 3.9998, RMSE 5.0056 and R² 0.7946.')
sub('9.2  Anomaly detection and false-alarm tradeoffs')
table(['Evaluation','Recall before / after','F1 before / after','FPR before / after'],[
('30 reserved VMs, bounded raw bursts','40.72% / 77.62%','0.5391 / 0.7349','0.315% / 1.021%'),
('NAB 39-series descriptive CV','8.40% / 24.04%','0.1105 / 0.2276','2.102% / 5.959%')
],[2.7,1.42,1.4,1.48],'Table 3  Recall gains relative to previous detectors, with false-positive costs')
p('The VM comparison uses 127,423 common eligible rows with three-step bursts of 30 CPU or 20 memory percentage points, bounded to 0-100%. Memory-burst recall improves from 1.48% to 70.18%. For smaller one-step 15/10-point bursts, recall reaches 51.59%, showing that small anomalies remain difficult. The VM FPR is measured on unchanged observations within an injected-data probe, not reviewed real normal operation.','ReportSmall')
p('NAB macro point recall improves while 37 of 39 event windows remain detected. Event recall credits any alert in a window and is easier than point recall. The hybrid FPR reaches 11.96% on the original 16-series subgroup and 19.75% on the additional synthetic corpus. These results do not establish high real-incident accuracy; primary-VM incident labels are unavailable.','ReportSmall')
sub('9.3  Controller evaluation')
p('Six scenarios, three policies and three disjoint evaluation seeds produce 54 runs. Each policy receives identical seeded arrivals and faults without future-schedule access. All runs have zero request-conservation error. Scenario results below are finite simulator observations in internal cost units, not production savings estimates.','ReportSmall')

# BODY PAGE 8
page();h('9  RESULTS AND SCREENSHOTS  continued')
table(['Scenario / metric','Fixed','Threshold','AI'],[
('Traffic spike / failed requests','836.3 ± 67.7','0 ± 0','0 ± 0'),
('Traffic spike / cost','960.0 ± 0.0','1650.7 ± 100.2','1434.7 ± 30.3'),
('Server crash / recovery ticks','None resolved','5.0 ± 0.0','5.0 ± 0.0'),
('Low demand / cost','800.0 ± 0.0','493.3 ± 7.5','416.0 ± 0.0'),
('Forced recovery failure / cost','288.0 ± 0.0','288.0 ± 0.0','320.0 ± 0.0')
],[3.0,1.33,1.34,1.33],'Table 4  Selected controller results; mean ± population standard deviation over three seeds')
p('AI costs 13.1% less than threshold during the traffic spike while both avoid request losses. Both recover a crashed server in five ticks. Under forced recovery failure, AI costs more without resolving the exhausted fault; superiority is therefore scenario dependent.','ReportSmall')
pic(BASE/'docs/figures/fixed_topology.png',6.15,'Figure 3  Live topology and selected-server telemetry in the operations dashboard')
pic(TMP/'model_confirmation_crop.png',6.5,'Figure 4  Dashboard evidence for independent memory and bounded-burst confirmation')

# BODY PAGE 9
page();h('10  FUTURE SCOPE')
p('The next scientific priority is independent operational validation: collect reviewed incident and normal windows, freeze the detector and report precision, recall, false alarms, delay and coverage. Broader VM cohorts and additional workload regimes should test forecast transfer and small-burst sensitivity. NAB development needs an untouched real-series estimate and calibration that reduces false alarms. Controller ablations should vary objective terms, capacity assumptions and budgets; request-level latency and deadlines would strengthen service-level evaluation.')
p('Deployment beyond the local demonstrator would require production telemetry integration, authenticated control, durable work queues, engine restoration and cloud-specific actuators with operational rollback. These are future extensions; the present implementation does not claim public-cloud recovery or production readiness.')
h('11  CONCLUSION')
p('CloudPilot integrates genuine resource models with causal data preparation, constrained actions and verifiable recovery in a functioning dashboard. The measured improvements include lower memory error on unseen VMs and higher bounded-burst anomaly recall. Seeded experiments show that predictive control can avoid traffic-spike request loss at lower cost than a reactive policy in the tested scenario, while preserving request accounting. False alarms, remaining transfer gaps and unresolved forced faults define the current limits. The project demonstrates an inspectable prediction-to-recovery pipeline whose claims are tied to reproducible evidence.')
h('12  REFERENCES')
refs=[
'[1] L. Breiman, “Random forests,” Machine Learning, vol. 45, pp. 5-32, 2001. doi: 10.1023/A:1010933404324.',
'[2] T. Chen and C. Guestrin, “XGBoost: A scalable tree boosting system,” ACM SIGKDD, pp. 785-794, 2016. doi: 10.1145/2939672.2939785.',
'[3] F. T. Liu, K. M. Ting and Z.-H. Zhou, “Isolation forest,” IEEE ICDM, pp. 413-422, 2008. doi: 10.1109/ICDM.2008.17.',
'[4] A. Lavin and S. Ahmad, “Evaluating real-time anomaly detection algorithms: The Numenta Anomaly Benchmark,” IEEE ICMLA, 2015. arXiv:1510.03336. Data and labels: https://github.com/numenta/NAB.',
'[5] S. Shen, V. van Beek and A. Iosup, “Statistical characterization of business-critical workloads hosted in cloud datacenters,” IEEE/ACM CCGrid, pp. 465-474, 2015.',
'[6] K. Rzadca et al., “Autopilot: Workload autoscaling at Google,” ACM EuroSys, 2020. doi: 10.1145/3342195.3387524.',
'[7] CloudPilot AI project evidence, verified 18 November 2026: models/evaluation_metrics.json; models/accuracy_comparison.json; models/anomaly_recall_comparison.json; data/synthetic/controller_comparison.json. Forecast/anomaly release: cloudpilot-20261117T192436443259Z. Controller experiments retain their original separately recorded model version.'
]
for t in refs:p(t,'ReportReference')
doc.save(TMP/'body_generated.docx')

# Edit the retained template package in place and preserve all opaque original parts.
with ZipFile(REF) as z:parts={i.filename:z.read(i.filename) for i in z.infolist()}
root=E.fromstring(parts['word/document.xml']);body=root.find('w:body',NS);orig=list(body)
def text(e):return ''.join(e.xpath('.//w:t/text()',namespaces=NS))
def replace_text(e,new):
    ts=e.xpath('.//w:t',namespaces=NS)
    if ts:
        ts[0].text=new
        for x in ts[1:]:x.text=''
    else:
        r=E.SubElement(e,qn('w:r'));E.SubElement(r,qn('w:t')).text=new
def setp(e,t,size=None,bold=None):
    # Retain paragraph shape/format, replace text runs, leaving drawing anchors alone.
    runs=e.findall('w:r',NS);pr=deepcopy(runs[0].find('w:rPr',NS)) if runs and runs[0].find('w:rPr',NS) is not None else E.Element(qn('w:rPr'))
    for x in list(e):
        if x.tag!=qn('w:pPr') and not x.xpath('.//w:pict | .//w:drawing',namespaces=NS):e.remove(x)
    r=E.SubElement(e,qn('w:r'));r.append(pr)
    if size:
        for key in ['sz','szCs']:
            v=pr.find('w:'+key,NS)
            if v is None:v=E.SubElement(pr,qn('w:'+key))
            v.set(qn('w:val'),str(int(size*2)))
    if bold is not None:
        v=E.SubElement(pr,qn('w:b'));v.set(qn('w:val'),'1' if bold else '0')
    for i,line in enumerate(t.split('\n')):
        if i:E.SubElement(r,qn('w:br'))
        E.SubElement(r,qn('w:t')).text=line
def ppr(e):
    v=e.find('w:pPr',NS)
    if v is None:v=E.Element(qn('w:pPr'));e.insert(0,v)
    return v
def attr(e,tag,**kwargs):
    par=ppr(e);x=par.find('w:'+tag,NS)
    if x is None:x=E.SubElement(par,qn('w:'+tag))
    for k,v in kwargs.items():x.set(qn('w:'+k),str(v))
def rows4(tbl,mode):
    trs=tbl.findall('w:tr',NS);template=deepcopy(trs[0])
    for tr in trs:tbl.remove(tr)
    for name,prn in MEMBERS:
        tr=deepcopy(template)
        cells=tr.findall('w:tc',NS)
        if mode=='cover':
            for c,val in zip(cells,[name,prn]):
                ps=c.findall('w:p',NS);setp(ps[0],val,size=12,bold=True)
                for x in ps[1:]:c.remove(x)
                attr(ps[0],'spacing',before=0,after=40,line=240,lineRule='auto');attr(ps[0],'ind',left=0,right=0);attr(ps[0],'jc',val='left')
        else:
            ps=cells[0].findall('w:p',NS);setp(ps[0],f'Name:  {name}\nPRN No:  {prn}',size=12,bold=False)
            for x in ps[1:]:cells[0].remove(x)
            attr(ps[0],'spacing',before=0,after=150,line=260,lineRule='auto');attr(ps[0],'ind',left=0,right=0)
        # Remove fixed-height constraints; preserve template's blank signature column.
        for x in tr.xpath('./w:trPr/w:trHeight',namespaces=NS):x.getparent().remove(x)
        tbl.append(tr)
    if mode=='cover':
        pr=tbl.find('w:tblPr',NS);wi=pr.find('w:tblInd',NS);wi.set(qn('w:w'),'1800')
        for x,w in zip(tbl.findall('w:tblGrid/w:gridCol',NS),[3700,2800]):x.set(qn('w:w'),str(w))
        for tr in tbl.findall('w:tr',NS):
            for c,w in zip(tr.findall('w:tc',NS),[3700,2800]):c.find('w:tcPr/w:tcW',NS).set(qn('w:w'),str(w))
    if mode=='ack':
        for x in tbl.findall('w:tblGrid/w:gridCol',NS):x.set(qn('w:w'),'7000')
        for c in tbl.findall('w:tr/w:tc',NS):c.find('w:tcPr/w:tcW',NS).set(qn('w:w'),'7000')

setp(orig[10],'AI-Based Cloud Resource Prediction, Anomaly\nDetection and Automated Recovery',size=16,bold=True)
attr(orig[10],'spacing',before=0,after=0,line=380,lineRule='auto');attr(orig[10],'ind',left=0,right=0)
rows4(orig[13],'cover')
# Compensate only editable spacer capacity for two extra members and a two-line title.
for i in [14,15,16,17,18]:body.remove(orig[i])
ts=orig[28].xpath('.//w:t',namespaces=NS)
full=text(orig[28]).replace('(Project Title)',TITLE).replace(TITLE+' “',TITLE+'”')
setp(orig[28],full,size=12,bold=False)
# Keep the certificate's original emphasis when expanding its title slot.
emphasis=[TITLE,'Third Year, Bachelor of Technology in Computer Science and Engineering (B.Tech. CSE), Semester V','Foundation of Artificial Intelligence & Machine Learning (CSE3001P)','2026–27']
for run in list(orig[28].findall('w:r',NS)):orig[28].remove(run)
for frag in re.split('('+'|'.join(re.escape(x) for x in emphasis)+')',full):
    if not frag:continue
    rr=E.SubElement(orig[28],qn('w:r'));pp=E.SubElement(rr,qn('w:rPr'));sz=E.SubElement(pp,qn('w:sz'));sz.set(qn('w:val'),'24')
    if frag in emphasis:E.SubElement(pp,qn('w:b'))
    tt=E.SubElement(rr,qn('w:t'));tt.set('{http://www.w3.org/XML/1998/namespace}space','preserve');tt.text=frag
setp(orig[31],f'1. {MEMBERS[0][0]}     PRN No.: {MEMBERS[0][1]}',size=12,bold=False)
attr(orig[31],'ind',left=400,right=0,hanging=0)
attr(orig[31],'spacing',line=300,lineRule='auto',after=60)
at=orig[31]
for i,(name,prn) in enumerate(MEMBERS[1:],2):
    e=deepcopy(orig[31]);setp(e,f'{i}. {name}     PRN No.: {prn}',size=12,bold=False);at.addnext(e);at=e
for i in [32,33,34,35]:body.remove(orig[i])
decl=text(orig[68]).replace('(Title)',TITLE).replace('I/We','We').replace('I/we','we').replace('my/our','our').replace('me/us','us')
setp(orig[68],decl,size=12,bold=False)
rows4(orig[73],'declaration');rows4(orig[115],'ack')
for i in [74,75,76,77,116,117,118,119]:body.remove(orig[i])
for i in [99,129]:body.remove(orig[i])
attr(orig[102],'spacing',before=62)
attr(orig[132],'spacing',before=85)
# Make signature names fit naturally without the original short-name tab stops.
for tbl in [orig[73],orig[115]]:
    for par in tbl.findall('.//w:p',NS):
        for tabs in par.findall('w:pPr/w:tabs',NS):tabs.getparent().remove(tabs)

# Update contents text, preserving its source heading and section layout.
toc=[('DECLARATION','i'),('ACKNOWLEDGEMENT','ii'),('ABSTRACT','1'),('1  INTRODUCTION','1'),('2  PROBLEM STATEMENT','1'),('3  OBJECTIVES','2'),('4  LITERATURE SURVEY / EXISTING SYSTEM','2'),('5  PROPOSED SYSTEM','3'),('6  SYSTEM REQUIREMENTS','3'),('7  SYSTEM DESIGN / ARCHITECTURE / FLOWCHART','4'),('8  METHODOLOGY / IMPLEMENTATION','5-6'),('9  RESULTS AND SCREENSHOTS','7-8'),('10  FUTURE SCOPE','9'),('11  CONCLUSION','9'),('12  REFERENCES','9')]
for e in orig[138:171]:
    if e.getparent() is body:body.remove(e)
anchor=orig[137]
for title,num in toc:
    a=deepcopy(orig[138]);setp(a,title+'\t'+num,size=12,bold=False)
    pr=ppr(a)
    for x in pr.findall('w:numPr',NS)+pr.findall('w:tabs',NS):pr.remove(x)
    tabs=E.SubElement(pr,qn('w:tabs'));tab=E.SubElement(tabs,qn('w:tab'));tab.set(qn('w:val'),'right');tab.set(qn('w:leader'),'dot');tab.set(qn('w:pos'),'10000')
    # Convert literal tab into a proper Word tab element.
    for r in a.findall('w:r',NS):
        for tx in list(r.findall('w:t',NS)):
            if '\t' in (tx.text or ''):
                left,right=tx.text.split('\t');tx.text=left;E.SubElement(r,qn('w:tab'));E.SubElement(r,qn('w:t')).text=right
    attr(a,'ind',left=0,right=0);attr(a,'spacing',before=0,after=90,line=260,lineRule='auto');attr(a,'jc',val='left')
    anchor.addnext(a);anchor=a
for txt in ['FIGURES:  Architecture and control flow (4); dashboard topology and confirmation (8).','TABLES:  Requirements (3); forecast accuracy and anomaly comparison (7); controller results (8).']:
    a=deepcopy(orig[138]);setp(a,txt,size=10,bold=False);attr(a,'ind',left=0,right=0);attr(a,'spacing',before=180,after=0,line=250,lineRule='auto');anchor.addnext(a);anchor=a
# Restore the source TOC's bottom roman-number position after replacing its longer example outline.
attr(orig[171],'spacing',before=5392,after=0)

# Replace the final blank reference body with generated technical pages.
for e in orig[173:225]:
    if e.getparent() is body:body.remove(e)
with ZipFile(TMP/'body_generated.docx') as z:bp={n:z.read(n) for n in z.namelist()}
br=E.fromstring(bp['word/document.xml']);bbody=br.find('w:body',NS)
rels=E.fromstring(parts['word/_rels/document.xml.rels']);brel=E.fromstring(bp['word/_rels/document.xml.rels'])
RIDNS='http://schemas.openxmlformats.org/package/2006/relationships'
ridmap={};maxrid=max([int(x.get('Id')[3:]) for x in rels if x.get('Id','').startswith('rId')])
newparts={}
for rel in brel:
    if rel.get('Type','').endswith('/image'):
        maxrid+=1;newid=f'rId{maxrid}';target=rel.get('Target');newtarget='media/report_'+Path(target).name
        e=deepcopy(rel);e.set('Id',newid);e.set('Target',newtarget);rels.append(e);ridmap[rel.get('Id')]=newid
        newparts['word/'+newtarget]=bp['word/'+target]
for e in list(bbody):
    if e.tag==qn('w:sectPr'):continue
    e=deepcopy(e)
    for x in e.iter():
        for a,val in list(x.attrib.items()):
            if a.startswith('{'+R+'}') and val in ridmap:x.set(a,ridmap[val])
    body.insert(len(body)-1,e)
styles=E.fromstring(parts['word/styles.xml']);bst=E.fromstring(bp['word/styles.xml'])
for st in bst:
    if st.get(qn('w:styleId'),'').startswith('Report'):styles.append(deepcopy(st))

# A true PAGE field for body numbering, with the original front pages unchanged.
sect=body.find('w:sectPr',NS)
mar=sect.find('w:pgMar',NS);mar.set(qn('w:top'),'1080');mar.set(qn('w:bottom'),'936');mar.set(qn('w:footer'),'720')
sect.find('w:pgBorders',NS).set(qn('w:display'),'allPages')
pg=E.SubElement(sect,qn('w:pgNumType'));pg.set(qn('w:start'),'1');pg.set(qn('w:fmt'),'decimal')
footer=E.Element(qn('w:ftr'),nsmap={'w':W});par=E.SubElement(footer,qn('w:p'));pr=E.SubElement(par,qn('w:pPr'));jc=E.SubElement(pr,qn('w:jc'));jc.set(qn('w:val'),'center')
r=E.SubElement(par,qn('w:r'));rp=E.SubElement(r,qn('w:rPr'));rf=E.SubElement(rp,qn('w:rFonts'));rf.set(qn('w:ascii'),'Times New Roman');rf.set(qn('w:hAnsi'),'Times New Roman');sz=E.SubElement(rp,qn('w:sz'));sz.set(qn('w:val'),'22')
f=E.SubElement(r,qn('w:fldChar'));f.set(qn('w:fldCharType'),'begin');r=E.SubElement(par,qn('w:r'));E.SubElement(r,qn('w:instrText')).text=' PAGE ';r=E.SubElement(par,qn('w:r'));f=E.SubElement(r,qn('w:fldChar'));f.set(qn('w:fldCharType'),'separate');r=E.SubElement(par,qn('w:r'));E.SubElement(r,qn('w:t')).text='1';r=E.SubElement(par,qn('w:r'));f=E.SubElement(r,qn('w:fldChar'));f.set(qn('w:fldCharType'),'end')
maxrid+=1;rid=f'rId{maxrid}';rel=E.SubElement(rels,'{'+RIDNS+'}Relationship');rel.set('Id',rid);rel.set('Type',R+'/footer');rel.set('Target','footer_report.xml')
fr=E.Element(qn('w:footerReference'));fr.set(qn('w:type'),'default');fr.set('{'+R+'}id',rid);sect.insert(0,fr)
newparts['word/footer_report.xml']=E.tostring(footer,xml_declaration=True,encoding='UTF-8',standalone=True)
ct=E.fromstring(parts['[Content_Types].xml']);C='http://schemas.openxmlformats.org/package/2006/content-types';ov=E.SubElement(ct,'{'+C+'}Override');ov.set('PartName','/word/footer_report.xml');ov.set('ContentType','application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml')
if not any(x.get('Extension')=='png' for x in ct):
    de=E.SubElement(ct,'{'+C+'}Default');de.set('Extension','png');de.set('ContentType','image/png')
settings=E.fromstring(parts['word/settings.xml']);up=settings.find('w:updateFields',NS)
if up is None:up=E.SubElement(settings,qn('w:updateFields'))
up.set(qn('w:val'),'true')
modified={'word/document.xml':root,'word/styles.xml':styles,'word/_rels/document.xml.rels':rels,'[Content_Types].xml':ct,'word/settings.xml':settings}
for name,el in modified.items():parts[name]=E.tostring(el,xml_declaration=True,encoding='UTF-8',standalone=True)
parts.update(newparts)
with ZipFile(FINAL,'w',ZIP_DEFLATED) as z:
    for n,b in parts.items():z.writestr(n,b)
refhash=hashlib.sha256(REF.read_bytes()).hexdigest()
audit={'reference_sha256':refhash,'final':str(FINAL),'members':MEMBERS,'title':TITLE,'package_changes':list(modified),'new_parts':list(newparts),'body_pages_planned':9,'total_pages_planned':15}
with ZipFile(REF) as z:
    audit['preserve_only_parts_unchanged']=all(parts[n]==z.read(n) for n in z.namelist() if n not in modified)
assert audit['preserve_only_parts_unchanged']
(TMP/'build_audit.json').write_text(json.dumps(audit,indent=2),encoding='utf-8')
print(FINAL)
print('Preserve-only package parts unchanged:',audit['preserve_only_parts_unchanged'])
