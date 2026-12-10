const $=s=>document.querySelector(s);
let me=null, classes=[], activeClass=null, page="Dashboard";
let org=[], courseView=null, courseSectionFilter="", studentRows=[], studentFilter={q:"",course:"",rfid:""};
let dashTimer=null;
const DAYS=["Sun","Mon","Tue","Wed","Thu","Fri","Sat"];
const YEARS=["1st Year","2nd Year","3rd Year","4th Year","5th Year","Other"];
const yearOptions=(sel="")=>YEARS.map(y=>`<option${y===sel?" selected":""}>${y}</option>`).join("");
const localDate=(d=new Date())=>d.toLocaleDateString("en-CA");
const hm=t=>String(t||"").slice(0,5);
async function api(url,opts={}) {
 const r=await fetch("/api"+url,{credentials:"same-origin",headers:{"Content-Type":"application/json",...(opts.headers||{})},...opts});
 const data=await r.json().catch(()=>({}));
 if(!r.ok) throw Error(data.error||"Request failed"); return data;
}
function esc(s){return String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));}

function applyTheme(theme){
 const chosen=theme==="dark"?"dark":"light"; document.documentElement.dataset.theme=chosen;
 localStorage.setItem("attendify.theme",chosen);
 const label=chosen==="dark"?"Use light mode":"Use dark mode";
 [$("#themeToggleLanding"),$("#themeToggleApp")].filter(Boolean).forEach(b=>b.textContent=label);
}
function initTheme(){applyTheme(localStorage.getItem("attendify.theme")||"light");}
["#themeToggleLanding","#themeToggleApp"].forEach(sel=>{const b=$(sel);if(b)b.onclick=()=>applyTheme(document.documentElement.dataset.theme==="dark"?"light":"dark");});
document.addEventListener("click",e=>{const b=e.target.closest("[data-toggle-password]");if(!b)return;const input=document.getElementById(b.dataset.togglePassword);if(!input)return;const show=input.type==="password";input.type=show?"text":"password";b.textContent=show?"Hide":"Show";b.setAttribute("aria-label",show?"Hide password":"Show password");});
initTheme();
const DEMO_FRIDAY=[["07:30","10:00","Data Structures and Algorithms"],["10:00","11:30","PATHFIT"],["13:00","14:30","Discrete Mathematics 2"],["14:30","16:00","Embedded Systems"]];
function renderLandingTimetable(){
 const el=document.getElementById("ttList");if(!el)return;
 const now=new Date(),mins=now.getHours()*60+now.getMinutes(),isFri=now.getDay()===5;
 const toMin=t=>{const [h,m]=t.split(":").map(Number);return h*60+m;},A=7*60,B=16.5*60,pct=v=>((v-A)/(B-A)*100).toFixed(2)+"%";
 const nowAt=isFri&&mins>=A&&mins<=B?pct(mins):null;
 el.innerHTML=DEMO_FRIDAY.map(([s,e,n])=>{const a=toMin(s),b=toMin(e),live=isFri&&mins>=a&&mins<b,done=isFri&&mins>=b;
  const tag=live?"In session":done?"Ended":isFri?"Later today":"";
  return `<div class="tt-row${live?" live":""}${done?" done":""}"><div class="tt-time">${s} – ${e}</div><div class="tt-name">${n}<div class="tt-bar" style="--l:${pct(a)};--w:${((b-a)/(B-A)*100).toFixed(2)}%${nowAt?`;--n:${nowAt}`:""}"><i></i>${nowAt?"<u></u>":""}</div></div><span class="tt-tag">${tag}</span></div>`;}).join("");
 const note=document.getElementById("ttNote");
 if(note)note.textContent=isFri?"Example timetable. Today is Friday, so the class in session is highlighted. Your administrator sets the real timetable in the app.":"Example timetable for a Friday. Your administrator sets the real one in the app.";
}
renderLandingTimetable();setInterval(renderLandingTimetable,30000);

function bindProfessorSearch(searchEl, selectEl, professors, selectedId=null){
 const render=(term="")=>{const q=term.trim().toLowerCase();const filtered=professors.filter(u=>`${u.full_name} ${u.username}`.toLowerCase().includes(q));selectEl.innerHTML=filtered.map(u=>`<option value="${u.id}">${esc(u.full_name)} — ${esc(u.username)}</option>`).join("");if(selectedId!=null&&filtered.some(u=>String(u.id)===String(selectedId)))selectEl.value=String(selectedId);else if(filtered.length)selectEl.selectedIndex=0;};
 searchEl.addEventListener("input",()=>render(searchEl.value));render();
}
function pickProfessor(professors, selectedId){
 return new Promise(resolve=>{
  const dlg=document.createElement("dialog");dlg.innerHTML=`<form method="dialog" class="panel" style="min-width:min(420px,85vw)"><h3>Assign professor</h3><label>Search professor name<input id="profSearchEdit" type="search" placeholder="Type a professor name or username"></label><label>Professor<select id="profChoiceEdit" required></select></label><div class="row"><button value="cancel" class="secondary">Cancel</button><button value="ok">Use professor</button></div></form>`;document.body.appendChild(dlg);const search=dlg.querySelector("#profSearchEdit"),select=dlg.querySelector("#profChoiceEdit");bindProfessorSearch(search,select,professors,selectedId);dlg.addEventListener("close",()=>{const value=dlg.returnValue==="ok"?Number(select.value):null;dlg.remove();resolve(value);},{once:true});dlg.showModal();
 });
}
async function init(){
 try{const d=await api("/me");if(!d.user){showLogin();return;}me=d.user;if(d.active_class_id)activeClass=Number(d.active_class_id);await enter();}
 catch{showLogin();}
}
function showLogin(){$("#login").classList.remove("hidden");$("#app").classList.add("hidden");}
$("#loginForm").addEventListener("submit",async e=>{e.preventDefault();$("#loginError").textContent="";
 try{await api("/login",{method:"POST",body:JSON.stringify({username:$("#username").value,password:$("#password").value})});await init();}
 catch(err){$("#loginError").textContent=err.message;}});
$("#showStudentRegister").onclick=()=>{$("#signInPanel").classList.add("hidden");$("#studentRegisterPanel").classList.remove("hidden");};
$("#backToSignIn").onclick=()=>{$("#studentRegisterPanel").classList.add("hidden");$("#signInPanel").classList.remove("hidden");};
$("#studentRegisterForm").addEventListener("submit",async e=>{e.preventDefault();const data=Object.fromEntries(new FormData(e.target));$("#studentRegisterError").textContent="";if(data.password!==data.confirm_password){$("#studentRegisterError").textContent="Passwords do not match.";return;}delete data.confirm_password;try{const result=await api("/student-register",{method:"POST",body:JSON.stringify(data)});await api("/login",{method:"POST",body:JSON.stringify({username:result.username,password:data.password})});await init();}catch(err){$("#studentRegisterError").textContent=err.message;}});
$("#logout").onclick=async()=>{try{await reader.disconnect();}catch{}await api("/logout",{method:"POST"});me=null;activeClass=null;showLogin();updateChip();};
async function enter(){
 $("#login").classList.add("hidden");$("#app").classList.remove("hidden");
 $("#who").textContent=`${me.full_name} · ${me.role}`;
 const isStudent=me.role==="student";
 const links=isStudent?["My Attendance"]:me.role==="admin"?["Dashboard","Live Scan","Students","Professors","Classes","Departments","Attendance","Reports"]:["Dashboard","Live Scan","My Classes","Students","Attendance","Reports"];
 $("#nav").innerHTML=links.map(x=>`<button data-page="${x}">${x}</button>`).join("");
 $("#nav").querySelectorAll("button").forEach(b=>b.onclick=()=>{courseView=null;loadPage(b.dataset.page);});
 $("#classSelect").classList.toggle("hidden",isStudent);$("#statusChip").classList.toggle("hidden",isStudent);
 if(isStudent){classes=[];activeClass=null;loadPage("My Attendance");return;}
 classes=(await api("/classes")).classes;
 $("#classSelect").innerHTML='<option value="">Select active class</option>'+classes.map(c=>`<option value="${c.id}">${esc(c.class_code)} — ${esc(c.class_name)}</option>`).join("");
 if(activeClass&&!classes.some(c=>c.id===activeClass))activeClass=null;
 if(activeClass) $("#classSelect").value=activeClass;
 startScannerServices();
 $("#classSelect").onchange=async()=>{if(!$("#classSelect").value)return;try{await api(`/classes/${$("#classSelect").value}/active`,{method:"POST"});activeClass=Number($("#classSelect").value);onActiveClassChanged();loadPage(page);}catch(e){alert(e.message);}};
 loadPage("Dashboard");
}
function requireClass(){if(!activeClass){$("#content").innerHTML='<div class="panel">Select a class from the top-right selector first.</div>';return false;}return true;}
async function loadPage(p){
 page=p;if(dashTimer){clearInterval(dashTimer);dashTimer=null;}$("#pageTitle").textContent=p;$("#subtitle").textContent=`Signed in as ${me.role}`;
 $("#nav").querySelectorAll("button").forEach(b=>b.classList.toggle("active",b.dataset.page===p));
 try{
 if(p==="My Attendance"&&me.role==="student") return await studentAttendance();
 if(p==="Dashboard"||p==="Reports") return await dashboard();
 if(p==="Students") return await (me.role==="admin"?adminStudents():classStudents());
 if(p==="Professors") return await professors();
 if(p==="Classes"||p==="My Classes") return await classList();
 if(p==="Departments") return await departmentsPage();
 if(p==="Attendance") return await attendance();
 if(p==="Live Scan") return await scanPage();
 }catch(e){$("#content").innerHTML=`<div class="panel error">${esc(e.message)}</div>`;}
}
function scheduleRows(list,showProf){
 if(!list.length)return '<div class="tt-empty">No classes are scheduled for today.</div>';
 const toMin=t=>{const [h,m]=t.split(":").map(Number);return h*60+m;};
 const A=6*60,B=20*60,pct=v=>((v-A)/(B-A)*100).toFixed(2)+"%";const now=new Date(),mins=now.getHours()*60+now.getMinutes();
 return list.map(c=>{const a=toMin(c.start),b=toMin(c.end);
  const tag=c.state==="live"?"In session":c.state==="done"?"Ended":`Starts ${c.start}`;
  return `<div class="tt-row ${c.state==="live"?"live":""} ${c.state==="done"?"done":""}"><div class="tt-time">${c.start} – ${c.end}</div><div class="tt-name">${esc(c.class_name)}<span class="tt-sub">${esc(c.class_code)}${showProf?" · "+esc(c.professor_name):""} · ${c.student_count} student${c.student_count===1?"":"s"}</span><div class="tt-bar" style="--l:${pct(a)};--w:${((b-a)/(B-A)*100).toFixed(2)}%;--n:${pct(mins)}"><i></i><u></u></div></div><span class="tt-tag">${tag}</span></div>`;}).join("");
}
function readerPanelHtml(d){
 const online=d.registered&&d.online,s=d.seconds_since_seen;
 const seen=s==null?"Never":s<=1?"Just now":s<90?`${s} seconds ago`:`${Math.round(s/60)} minutes ago`;
 const rssi=d.wifi_rssi,sig=rssi==null?"—":`${rssi} dBm · ${rssi>=-60?"strong":rssi>=-72?"fair":"weak"}`;
 const sess=d.in_session||[],names=sess.length?sess.map(x=>esc(x.class_name)+(x.phase==="early"?` (opens ${x.start})`:"")).join(", "):"No class in session";
 return `<div class="reader-head"><h3>RFID reader</h3><span class="chip ${online?"ok":"bad"}"><i></i>${!d.registered?"Not registered":online?"Online":"Offline"}</span></div>`+
 (!d.registered?'<p class="muted">No reader is registered yet. Start the server with the reader’s DEVICE_API_KEY in backend/.env.</p>':
 `<div class="kv"><div><span>Last heard from</span><b>${seen}</b></div><div><span>Wi-Fi signal</span><b>${esc(sig)}</b></div><div><span>Address</span><b>${esc(d.ip||"—")}</b></div><div><span>Scans waiting on the device</span><b>${d.queued_scans??"—"}</b></div><div><span>Recording attendance for</span><b>${names}</b></div></div>`+
 (online?"":'<p class="hint">The reader shows as offline when it has not contacted the server for about 10 seconds. Taps made meanwhile are saved on the device and sent when it reconnects.</p>'));
}
async function dashboard(){
 let stats="";
 if(activeClass){
  const s=await api(`/stats?class_id=${activeClass}&date=${localDate()}`);
  stats='<div class="grid">'+Object.entries({On_time:s.on_time||0,Late:s.late||0,Absent:s.absent||0,Excused:s.excused||0,Not_tapped_yet:s.pending||0}).map(([k,v])=>`<div class="panel stat ${k.toLowerCase()}"><span class="muted">${k.replace("_"," ")}</span><strong>${v}</strong></div>`).join("")+'</div>';
 }else stats='<div class="panel">Choose a class at the top right to see its summary for today.</div>';
 const [dev,sch]=await Promise.all([api("/device/status"),api("/schedule/today")]);
 $("#content").innerHTML=`<div class="panel" id="readerPanel">${readerPanelHtml(dev)}</div>
 <div class="panel"><h3>Today’s schedule <span class="muted" id="schedDay">· ${esc(sch.weekday)} ${esc(sch.date)}</span></h3><div class="tt" id="todayList">${scheduleRows(sch.sessions,me.role==="admin")}</div><p class="hint">The reader follows this timetable by itself. The class selector at the top only changes which class the Attendance and Live Scan pages show.</p></div>${stats}`;
 dashTimer=setInterval(async()=>{
  if(page!=="Dashboard"&&page!=="Reports"){clearInterval(dashTimer);dashTimer=null;return;}
  try{const [d2,s2]=await Promise.all([api("/device/status"),api("/schedule/today")]);
   const rp=$("#readerPanel"),tl=$("#todayList");if(rp)rp.innerHTML=readerPanelHtml(d2);if(tl)tl.innerHTML=scheduleRows(s2.sessions,me.role==="admin");}catch{}
 },3000);
}
const todayLabel={pending:"Not tapped yet",upcoming:"Upcoming",on_time:"On time",late:"Late",absent:"Absent",excused:"Excused"};
async function studentAttendance(){
 const now=new Date(),currentMonth=localDate(now).slice(0,7);
 const month=window.studentMonth||currentMonth,day=window.studentDay||"";
 const params=new URLSearchParams({month});if(day)params.set("day",day);
 const d=await api(`/student/attendance?${params}`);
 const st=d.student||{},today=d.today||[];
 const counts={on_time:0,late:0,absent:0,excused:0};d.attendance.forEach(r=>counts[r.status]=(counts[r.status]||0)+1);
 const notice=st.rfid_assigned?'<div class="notice ok"><b>Your RFID card is registered.</b>Tap it on the reader when you arrive for class.</div>'
  :'<div class="notice"><b>Your RFID card is not registered yet.</b>Please see the administrator in person so your card can be assigned. Taps cannot be recorded until then.</div>';
 $("#content").innerHTML=`${notice}
 <div class="panel"><h3>Today</h3><p class="muted" style="margin:0">${esc(st.full_name||"")} · ${esc(st.student_no||"")}${st.year_level?" · "+esc(st.year_level):""}</p>
 ${today.length?`<div class="today-list">${today.map(c=>`<div class="today-item"><div><b>${esc(c.class_name)}</b><small>${esc(c.start)} – ${esc(c.end)} · ${esc(c.class_code)}${c.time_in?" · tapped "+esc(c.time_in):""}</small></div><span class="badge ${esc(c.status)}">${esc(todayLabel[c.status]||c.status)}</span></div>`).join("")}</div>`:'<p class="muted" style="margin:12px 0 0">You have no classes scheduled today.</p>'}</div>
 <div class="panel"><h3>My attendance</h3><p class="muted">View your attendance records by month or choose a specific day.</p><div class="row filter-bar"><label>Month<input id="studentMonth" type="month" value="${esc(month)}"></label><label>Specific day (optional)<input id="studentDay" type="date" value="${esc(day)}" max="${localDate(now)}"></label><button id="studentFilter">Apply</button><button id="studentClear" class="secondary">Clear day</button></div><div class="grid">${Object.entries(counts).map(([k,v])=>`<div class="panel stat ${k}"><span class="muted">${k.replace("_"," ")}</span><strong>${v}</strong></div>`).join("")}</div><div class="table-wrap"><table><thead><tr><th>Date</th><th>Class</th><th>Time in</th><th>Time out</th><th>Status</th><th>Note</th></tr></thead><tbody>${d.attendance.length?d.attendance.map(r=>`<tr><td>${esc(r.attendance_date)}</td><td>${esc(r.class_code)} — ${esc(r.class_name)}</td><td>${esc(r.time_in||"—")}</td><td>${esc(r.time_out||"—")}</td><td>${badge(r.status)}</td><td>${esc(r.note||"")}</td></tr>`).join(""):'<tr><td colspan="6">No attendance records found for this period.</td></tr>'}</tbody></table></div></div>`;
 $("#studentFilter").onclick=()=>{window.studentMonth=$("#studentMonth").value||currentMonth;window.studentDay=$("#studentDay").value;studentAttendance();};
 $("#studentClear").onclick=()=>{window.studentDay="";studentAttendance();};
}

async function loadOrg(){org=(await api("/org")).departments;return org;}
function flatCourses(){return org.flatMap(d=>d.courses.map(c=>({...c,department_name:d.name,label:`${c.code} — ${c.name} · ${d.name}`})));}
function refreshClassSelect(){
 $("#classSelect").innerHTML='<option value="">Select active class</option>'+classes.map(c=>`<option value="${c.id}">${esc(c.class_code)} — ${esc(c.class_name)}</option>`).join("");
 if(activeClass&&classes.some(c=>c.id===activeClass))$("#classSelect").value=activeClass;
}
/* Search box + course select + section select. Typing in the search box narrows the course list and picks the first match. */
function bindCoursePicker(searchEl,courseSel,sectionSel,courses,selCourse=null,selSection=null,opts={}){
 const ph=opts.ph||{course:"No course",section:"No section"},skip=opts.exclude||new Set();
 const sectionsOf=()=>{const c=courses.find(x=>String(x.id)===courseSel.value);return c?c.sections.filter(x=>!skip.has(x.id)):[];};
 const renderSections=keep=>{const list=sectionsOf();sectionSel.innerHTML=`<option value="">${courseSel.value&&!list.length?"No available sections":ph.section}</option>`+list.map(x=>`<option value="${x.id}">${esc(x.name)}</option>`).join("");sectionSel.value=keep?String(keep):"";};
 const renderCourses=(term,keep)=>{const q=term.trim().toLowerCase();const list=courses.filter(c=>!q||c.label.toLowerCase().includes(q));
  courseSel.innerHTML=`<option value="">${q&&!list.length?"No matching course":ph.course}</option>`+list.map(c=>`<option value="${c.id}">${esc(c.label)}</option>`).join("");
  if(keep)courseSel.value=String(keep);else if(q&&list.length)courseSel.value=String(list[0].id);};
 searchEl.addEventListener("input",()=>{const q=searchEl.value.trim(),curC=courseSel.value,curS=sectionSel.value;renderCourses(searchEl.value,q?null:curC);renderSections(!q&&courseSel.value===curC?curS:"");});
 courseSel.addEventListener("change",()=>renderSections(""));
 renderCourses("",selCourse);renderSections(selSection);
}
async function adminStudents(){
 await loadOrg();const courses=flatCourses();
 $("#content").innerHTML=`<div class="panel"><h3>Register student</h3>
 <form id="studentForm" class="row"><label>Student number<input name="student_no" required></label><label>Full name<input name="full_name" required></label><label>Year level<select name="year_level" required><option value="">Select year</option>${yearOptions()}</select></label>
 <label>Search course<input id="regCourseSearch" type="search" placeholder="Type a course code or name"></label>
 <label>Course<select name="course_id" id="regCourse"></select></label><label>Section<select name="section_id" id="regSection"></select></label>
 <label>RFID UID<span class="input-group"><input name="rfid_uid" id="newUid"><button type="button" class="secondary" id="scanUidBtn">Scan card</button></span></label><button>Save student</button></form>
 ${courses.length?"":'<p class="muted">No courses exist yet. Create departments and courses on the Departments page first.</p>'}</div>
 <div class="panel"><h3>Students</h3><div class="row filter-bar"><label>Search<input id="stuSearch" type="search" placeholder="Name or student number" value="${esc(studentFilter.q)}"></label>
 <label>Course<select id="stuCourse"><option value="">All courses</option><option value="none">No course assigned</option>${courses.map(c=>`<option value="${c.id}">${esc(c.label)}</option>`).join("")}</select></label>
 <label>RFID card<select id="stuRfid"><option value="">All students</option><option value="none">Needs an RFID card</option></select></label></div><div id="studentList"></div></div>`;
 bindCoursePicker($("#regCourseSearch"),$("#regCourse"),$("#regSection"),courses);
 $("#stuCourse").value=studentFilter.course;$("#stuRfid").value=studentFilter.rfid;
 $("#stuRfid").onchange=e=>{studentFilter.rfid=e.target.value;refreshStudentList();};
 let t;$("#stuSearch").oninput=e=>{studentFilter.q=e.target.value;clearTimeout(t);t=setTimeout(refreshStudentList,250);};
 $("#stuCourse").onchange=e=>{studentFilter.course=e.target.value;refreshStudentList();};
 $("#scanUidBtn").onclick=async()=>{const uid=await captureUid();if(uid)$("#newUid").value=uid;};
 $("#studentForm").onsubmit=async e=>{e.preventDefault();const x=Object.fromEntries(new FormData(e.target));try{await api("/students",{method:"POST",body:JSON.stringify(x)});toast("Student saved.","success");adminStudents();}catch(err){alert(err.message);}};
 await refreshStudentList();
}
async function refreshStudentList(){
 const box=$("#studentList");if(!box)return;
 const p=new URLSearchParams({all:"1"});if(studentFilter.q.trim())p.set("q",studentFilter.q.trim());if(studentFilter.course)p.set("course_id",studentFilter.course);if(studentFilter.rfid)p.set("rfid","none");
 try{const d=await api("/students?"+p.toString());studentRows=d.students;box.innerHTML=studentTable(d.students);await wireStudentActions();}
 catch(e){box.innerHTML=`<p class="error">${esc(e.message)}</p>`;}
}
function studentTable(rows){const admin=me.role==="admin";return `<div class="table-wrap"><table><thead><tr><th>Student No.</th><th>Name</th><th>Year Level</th><th>Department</th><th>Course</th><th>Section</th><th>RFID UID</th>${admin?"<th>Status</th><th>Actions</th>":""}</tr></thead><tbody>${rows.length?rows.map(s=>`<tr><td>${esc(s.student_no)}</td><td>${esc(s.full_name)}</td><td>${esc(s.year_level||"—")}</td><td>${esc(s.department_name||"—")}</td><td>${esc(s.course_code||s.course_section||"—")}</td><td>${esc(s.section_name||"—")}</td><td>${s.rfid_uid?esc(s.rfid_uid):'<span class="badge needs-card">Needs card</span>'}</td>${admin?`<td><span class="badge ${s.is_active===0?"inactive":"active"}">${s.is_active===0?"Inactive":"Active"}</span></td><td class="actions"><button data-edit-student="${s.id}">Edit</button> <button class="secondary" data-scan-student="${s.id}">Scan card</button> <button class="secondary" data-toggle-student="${s.id}" data-active="${s.is_active===0?0:1}">${s.is_active===0?"Reactivate":"Deactivate"}</button> <button data-view-history="${s.id}">View History</button> <button class="danger" data-delete-student="${s.id}">Delete</button></td>`:""}</tr>`).join(""):`<tr><td colspan="${admin?9:7}">No students found.</td></tr>`}</tbody></table></div>`;}
function studentEditDialog(x){return new Promise(resolve=>{
 const dlg=document.createElement("dialog");
 dlg.innerHTML=`<form method="dialog" class="panel" style="min-width:min(460px,88vw);max-height:88vh;overflow:auto"><h3>Edit student</h3>
 <label>Student number<input name="student_no" required value="${esc(x.student_no)}"></label><label>Full name<input name="full_name" required value="${esc(x.full_name)}"></label><label>Year level<select name="year_level" required>${YEARS.includes(x.year_level)||!x.year_level?"":`<option selected>${esc(x.year_level)}</option>`}${x.year_level?"":'<option value="">Select year</option>'}${yearOptions(x.year_level||"")}</select></label>
 <label>Search course<input id="edCourseSearch" type="search" placeholder="Type a course code or name"></label>
 <label>Course<select name="course_id" id="edCourse"></select></label><label>Section<select name="section_id" id="edSection"></select></label>
 <label>RFID UID<input name="rfid_uid" value="${esc(x.rfid_uid||"")}" placeholder="Leave blank to clear"></label>
 <div class="row"><button value="cancel" class="secondary" formnovalidate>Cancel</button><button value="ok">Save changes</button></div></form>`;
 document.body.appendChild(dlg);const form=dlg.querySelector("form");
 bindCoursePicker(dlg.querySelector("#edCourseSearch"),dlg.querySelector("#edCourse"),dlg.querySelector("#edSection"),flatCourses(),x.course_id,x.section_id);
 dlg.addEventListener("close",()=>{let out=null;if(dlg.returnValue==="ok"){out={...Object.fromEntries(new FormData(form)),course_section:x.course_id?"":(x.course_section||"")};}dlg.remove();resolve(out);},{once:true});
 dlg.showModal();});}
async function wireStudentActions(){
 document.querySelectorAll("[data-edit-student]").forEach(b=>b.onclick=async()=>{const x=studentRows.find(v=>v.id===Number(b.dataset.editStudent));if(!x)return;const r=await studentEditDialog(x);if(!r)return;try{await api(`/students/${x.id}`,{method:"PUT",body:JSON.stringify(r)});toast("Student updated.","success");refreshStudentList();}catch(err){alert(err.message);}});
 document.querySelectorAll("[data-scan-student]").forEach(b=>b.onclick=async()=>{const id=Number(b.dataset.scanStudent);try{const x=studentRows.find(v=>v.id===id);if(!x)return;const uid=await captureUid({excludeStudentId:id});if(!uid)return;await api(`/students/${id}`,{method:"PUT",body:JSON.stringify({student_no:x.student_no,full_name:x.full_name,course_section:x.course_section,course_id:x.course_id,section_id:x.section_id,year_level:x.year_level||"",rfid_uid:uid})});toast(`Card assigned to ${x.full_name}.`,"success");refreshStudentList();}catch(e){alert(e.message);}});
 document.querySelectorAll("[data-toggle-student]").forEach(b=>b.onclick=async()=>{const active=b.dataset.active==="0";if(!confirm(`${active?"Reactivate":"Deactivate"} this student? Attendance history will be preserved.`))return;await api(`/students/${b.dataset.toggleStudent}/active`,{method:"POST",body:JSON.stringify({active})});refreshStudentList();});
 document.querySelectorAll("[data-view-history]").forEach(b=>b.onclick=async()=>{
  try{
   const d=await api(`/students/${b.dataset.viewHistory}/attendance-history`);
   const rows=d.history||[];
   const dlg=document.createElement("dialog");
   dlg.innerHTML=`<div class="panel" style="min-width:min(900px,90vw);max-height:80vh;overflow:auto"><div class="row" style="justify-content:space-between;align-items:center"><div><h3>Attendance History</h3><p class="muted">${esc(d.student.full_name)} — ${esc(d.student.student_no)}</p></div><button type="button" class="secondary" data-close-history>Close</button></div><div class="table-wrap"><table><thead><tr><th>Date</th><th>Class</th><th>Time in</th><th>Time out</th><th>Status</th><th>Source</th><th>Note</th></tr></thead><tbody>${rows.length?rows.map(r=>`<tr><td>${esc(r.attendance_date)}</td><td>${esc((r.class_code||"")+" — "+(r.class_name||""))}</td><td>${esc(r.time_in||"—")}</td><td>${esc(r.time_out||"—")}</td><td>${esc(r.status||"—")}</td><td>${esc(r.source||"—")}</td><td>${esc(r.note||"")}</td></tr>`).join(""):'<tr><td colspan="7">No recorded attendance history found.</td></tr>'}</tbody></table></div></div>`;
   document.body.appendChild(dlg);dlg.querySelector("[data-close-history]").onclick=()=>dlg.close();dlg.addEventListener("close",()=>dlg.remove(),{once:true});dlg.showModal();
  }catch(e){alert(e.message);}
 });
 document.querySelectorAll("[data-delete-student]").forEach(b=>b.onclick=async()=>{
  const student=studentRows.find(x=>x.id===Number(b.dataset.deleteStudent));if(!student)return;
  const warning=`You are about to PERMANENTLY DELETE ${student.full_name} (${student.student_no}).\n\nThis removes the student profile, student portal login, RFID assignment, class enrollments, and ALL attendance history. This cannot be undone.\n\nA student with the same ID can register again later, but the deleted history cannot be recovered.`;
  if(!confirm(warning))return;
  const pw=await passwordConfirmDialog("Permanently delete student",`Delete ${student.full_name} (${student.student_no}) and all associated records?`);
  if(pw===null)return;
  try{await api(`/students/${student.id}`,{method:"DELETE",body:JSON.stringify({password:pw})});toast("Student and all associated records permanently deleted.","success");await refreshStudentList();}
  catch(e){alert(e.message);}
 });
}
function importSummary(r){
 let msg=`Import complete: ${r.added} new student(s), ${r.enrolled} enrolled, ${r.already_enrolled} already in this class, ${r.skipped} skipped.`;
 if(r.name_differs&&r.name_differs.length)msg+=`\n\nThe name in your file differs from the existing record for ID: ${r.name_differs.join(", ")}. The existing names were kept. Ask the administrator to correct a name if the record is wrong.`;
 return msg;
}
async function classStudents(){
 if(!requireClass())return;
 const d=await api(`/classes/${activeClass}/students`), all=await api("/students");
 const available=all.students.filter(s=>!d.students.some(x=>x.id===s.id));
 $("#content").innerHTML=`<div class="panel"><h3>Add a student to this class</h3><p class="muted">Enter the student’s details. RFID cards are assigned by the administrator, in person.</p>
 <form id="newStudentForm" class="row"><label>IDNO<input name="student_no" required maxlength="50"></label><label>Names<input name="full_name" required maxlength="160"></label><label>YrLevel<select name="year_level" required><option value="">Select year</option>${yearOptions()}</select></label><button>Add student</button></form></div>
 <div class="panel"><h3>Import a class list</h3><p class="muted">Upload an Excel (.xlsx) or CSV file with the columns <b>IDNO | Names | YrLevel</b>, one student per row. New students are created and everyone in the file is enrolled in this class. Existing names are never overwritten.</p>
 <form id="rosterImportForm" class="row"><label>Class list file<input type="file" name="file" accept=".csv,.xlsx" required></label><button>Import students</button><a class="secondary download-template" href="/api/roster-template.xlsx">Download Excel template</a><a class="secondary download-template" href="/roster-template.csv" download>Download CSV template</a></form></div>
 <div class="panel"><h3>Assign an existing student</h3><p class="muted">Add a student who already has a profile. Their profile and RFID card are shared across classes.</p><form id="enrollForm" class="row"><label>Available students<select name="student_id" required ${available.length?"":"disabled"}>${available.length?available.map(s=>`<option value="${s.id}">${esc(s.student_no)} — ${esc(s.full_name)} (${esc(s.course_section||"No section")})</option>`).join(""):'<option value="">All active students are already enrolled</option>'}</select></label><button ${available.length?"":"disabled"}>Add to class</button></form></div>
 <div class="panel"><h3>Students in this class</h3><div class="table-wrap"><table><thead><tr><th>IDNO</th><th>Names</th><th>YrLevel</th><th>Course / Section</th><th>RFID card</th><th>Action</th></tr></thead><tbody>${d.students.length?d.students.map(s=>`<tr><td>${esc(s.student_no)}</td><td>${esc(s.full_name)}</td><td>${esc(s.year_level||"—")}</td><td>${esc(s.course_section)}</td><td>${s.rfid_uid?esc(s.rfid_uid):'<span class="badge needs-card">See admin</span>'}</td><td><button class="danger" data-remove-enrollment="${s.id}">Remove from class</button></td></tr>`).join(""):'<tr><td colspan="6">No students enrolled in this class yet.</td></tr>'}</tbody></table></div></div>`;
 $("#newStudentForm").onsubmit=async e=>{e.preventDefault();const x=Object.fromEntries(new FormData(e.target));try{const r=await api(`/classes/${activeClass}/new-student`,{method:"POST",body:JSON.stringify(x)});toast(r.created?"Student added and enrolled.":"Existing student enrolled.","success");await classStudents();}catch(err){alert(err.message);}};
 $("#rosterImportForm").onsubmit=async e=>{e.preventDefault();const formData=new FormData(e.target);try{const response=await fetch(`/api/classes/${activeClass}/import-students`,{method:"POST",credentials:"same-origin",body:formData});const result=await response.json().catch(()=>({}));if(!response.ok)throw Error(result.error||"Import failed.");const msg=importSummary(result);await classStudents();if(result.name_differs&&result.name_differs.length)alert(msg);else toast(msg,"success");}catch(err){alert(err.message);}};
 $("#enrollForm").onsubmit=async e=>{e.preventDefault();const studentId=Number(new FormData(e.target).get("student_id"));if(!studentId)return;try{await api(`/classes/${activeClass}/enroll`,{method:"POST",body:JSON.stringify({student_id:studentId})});await classStudents();}catch(err){alert(err.message);}};
 document.querySelectorAll("[data-remove-enrollment]").forEach(b=>b.onclick=async()=>{const sid=Number(b.dataset.removeEnrollment);const row=d.students.find(x=>x.id===sid);if(!confirm(`Remove ${row?.full_name||"this student"} from this class? Their student profile, RFID UID, and past attendance records will be preserved.`))return;try{await api(`/classes/${activeClass}/enroll/${sid}`,{method:"DELETE"});await classStudents();}catch(err){alert(err.message);}});
}
async function professors(){
 const d=await api("/users");
 const row=u=>`<tr><td>${esc(u.full_name)}</td><td>${esc(u.username)}</td><td>${esc(u.role)}</td><td><span class="badge ${u.is_active?"active":"inactive"}">${u.is_active?"Active":"Inactive"}</span></td><td><button data-edit-user="${u.id}">Edit</button> <button class="secondary" data-toggle-user="${u.id}" data-active="${u.is_active?1:0}">${u.is_active?"Deactivate":"Reactivate"}</button> ${u.role==="professor"?`<button class="danger" data-delete-user="${u.id}">Delete</button>`:""}</td></tr>`;
 const table=(rows,empty)=>`<div class="table-wrap"><table><thead><tr><th>Name</th><th>Username</th><th>Role</th><th>Status</th><th>Actions</th></tr></thead><tbody>${rows.length?rows.map(row).join(""):`<tr><td colspan="5">${empty}</td></tr>`}</tbody></table></div>`;
 const activeUsers=d.users.filter(u=>Number(u.is_active)!==0),inactiveUsers=d.users.filter(u=>Number(u.is_active)===0);
 $("#content").innerHTML=`<div class="panel"><h3>Create account</h3><form id="userForm" class="row"><label>Username<input name="username" required></label><label>Full name<input name="full_name" required></label><label>Temporary password<span class="input-group"><input id="profTempPassword" name="password" type="password" minlength="10" required><button class="secondary reveal-password" type="button" data-toggle-password="profTempPassword">Show</button></span></label><button>Create professor</button></form></div><div class="panel"><h3>Active Accounts (${activeUsers.length})</h3>${table(activeUsers,"No active accounts.")}</div><div class="panel"><h3>Inactive Accounts (${inactiveUsers.length})</h3>${table(inactiveUsers,"No inactive accounts.")}</div>`;
 $("#userForm").onsubmit=async e=>{e.preventDefault();try{await api("/users",{method:"POST",body:JSON.stringify({...Object.fromEntries(new FormData(e.target)),role:"professor"})});professors();}catch(err){alert(err.message);}};
 document.querySelectorAll("[data-edit-user]").forEach(b=>b.onclick=async()=>{const u=d.users.find(x=>x.id===Number(b.dataset.editUser));const username=prompt("Username:",u.username);if(username===null)return;const full_name=prompt("Full name:",u.full_name);if(full_name===null)return;await api(`/users/${u.id}`,{method:"PUT",body:JSON.stringify({username,full_name})});professors();});
 document.querySelectorAll("[data-toggle-user]").forEach(b=>b.onclick=async()=>{const active=b.dataset.active!=="1";if(!confirm(`${active?"Reactivate":"Deactivate"} this account?`))return;try{await api(`/users/${b.dataset.toggleUser}/active`,{method:"POST",body:JSON.stringify({active})});professors();}catch(e){alert(e.message);}});
 document.querySelectorAll("[data-delete-user]").forEach(b=>b.onclick=async()=>{if(!confirm("PERMANENTLY DELETE this account? Accounts assigned to classes and the last administrator are protected."))return;try{await api(`/users/${b.dataset.deleteUser}`,{method:"DELETE"});professors();}catch(e){alert(e.message);}});
}
function dayPickerHtml(selected=""){
 const on=new Set(String(selected||"").split(",").filter(Boolean));
 return `<div class="field-full"><span class="field-label">Class days <small class="muted">(click a day to select or unselect it)</small></span><div class="day-picker" data-day-picker>${DAYS.map(d=>`<button type="button" class="day-chip" data-day="${d}" aria-pressed="${on.has(d)}">${d}</button>`).join("")}</div><input type="hidden" name="schedule_days" value="${DAYS.filter(d=>on.has(d)).join(",")}"></div>`;
}
function wireDayPicker(root){
 const wrap=root.querySelector("[data-day-picker]"),hidden=root.querySelector('input[name="schedule_days"]');
 wrap.addEventListener("click",e=>{const b=e.target.closest(".day-chip");if(!b)return;
  b.setAttribute("aria-pressed",b.getAttribute("aria-pressed")==="true"?"false":"true");
  hidden.value=[...wrap.querySelectorAll(".day-chip")].filter(x=>x.getAttribute("aria-pressed")==="true").map(x=>x.dataset.day).join(",");});
}
/* Fields shared by "Assign professor" and "Edit assignment": course -> section, professor, days, time. */
function assignFieldsHtml(a={}){return `<label>Search course<input data-f="courseSearch" type="search" placeholder="Type a course code or name"></label>
 <label>Course<select name="course_id" data-f="course" required></select></label>
 <label>Section<select name="section_id" data-f="section" required></select></label>
 <label>Search professor<input data-f="profSearch" type="search" placeholder="Search by name or username"></label>
 <label>Professor<select name="professor_id" data-f="prof" required></select></label>
 ${dayPickerHtml(a.schedule_days||"")}
 <label>Start time<input name="school_start" type="time" required value="${esc(hm(a.school_start||"08:00"))}"></label>
 <label>End time<input name="school_end" type="time" required value="${esc(a.id?hm(a.school_end):"09:30")}"></label>
 <label>Grace minutes<input name="late_grace_minutes" type="number" min="0" required value="${esc(a.late_grace_minutes??0)}"></label>
 <label>Absent cutoff<input name="absent_cutoff" type="time" required value="${esc(hm(a.absent_cutoff||"09:00"))}"></label>
 <p class="hint field-full">The reader records attendance for this class from the start time to the end time, and taps up to 15 minutes before the start also count. A tap after the absent cutoff is marked absent.</p>`;}
function wireAssignFields(root,{courses,professors,exclude=new Set(),course=null,section=null,professor=null}){
 const f=k=>root.querySelector(`[data-f="${k}"]`);
 bindCoursePicker(f("courseSearch"),f("course"),f("section"),courses,course,section,{ph:{course:"Select a course",section:"Select a section"},exclude});
 bindProfessorSearch(f("profSearch"),f("prof"),professors,professor);
 wireDayPicker(root);
}
function assignmentEditDialog(c,ctx){return new Promise(resolve=>{
 const dlg=document.createElement("dialog");
 dlg.innerHTML=`<form method="dialog" class="panel" style="min-width:min(520px,90vw);max-height:88vh;overflow:auto"><h3>Edit assignment</h3><p class="muted" style="margin-top:0">${esc(c.class_name)} (${esc(c.class_code)})</p>${assignFieldsHtml(c)}
 <div class="row"><button value="cancel" class="secondary" formnovalidate>Cancel</button><button value="ok">Save changes</button></div></form>`;
 document.body.appendChild(dlg);const form=dlg.querySelector("form");
 const exclude=new Set(ctx.siblings.filter(x=>x.id!==c.id&&x.section_id).map(x=>x.section_id));
 wireAssignFields(dlg,{courses:ctx.courses,professors:ctx.professors,exclude,course:c.course_id,section:c.section_id,professor:c.professor_id});
 if(!c.section_id){dlg.querySelector('[data-f="course"]').required=false;dlg.querySelector('[data-f="section"]').required=false;}
 form.addEventListener("submit",e=>{if(e.submitter&&e.submitter.value==="ok"&&!form.querySelector('input[name="schedule_days"]').value){e.preventDefault();alert("Select at least one class day.");}});
 dlg.addEventListener("close",()=>{const out=dlg.returnValue==="ok"?Object.fromEntries(new FormData(form)):null;dlg.remove();resolve(out);},{once:true});
 dlg.showModal();});}
/* Asks the signed-in admin to re-enter their password. Resolves to the password, or null if cancelled. */
function passwordConfirmDialog(title,message){return new Promise(resolve=>{
 const dlg=document.createElement("dialog");
 dlg.innerHTML=`<form method="dialog" class="panel" style="min-width:min(460px,88vw)"><h3>${esc(title)}</h3><p>${esc(message)}</p><p><b>This cannot be undone.</b></p>
 <label>Enter your password to confirm<span class="input-group"><input id="confirmPw" type="password" name="pw" required autocomplete="current-password"><button class="secondary reveal-password" type="button" data-toggle-password="confirmPw">Show</button></span></label>
 <div class="row"><button value="cancel" class="secondary" formnovalidate>Cancel</button><button value="ok" class="danger">Delete permanently</button></div></form>`;
 document.body.appendChild(dlg);const form=dlg.querySelector("form");
 dlg.addEventListener("close",()=>{const out=dlg.returnValue==="ok"?form.pw.value:null;dlg.remove();resolve(out);},{once:true});
 dlg.showModal();form.pw.focus();});}
const daysPills=c=>c.schedule_days?c.schedule_days.split(",").map(d=>`<span class="pill">${d}</span>`).join(" "):'<span class="muted">Not set</span>';
const timeText=c=>`${hm(c.school_start)} – ${hm(c.school_end||c.absent_cutoff)}`;
const courseSectionText=c=>c.section_id?`${esc(c.course_code)} · ${esc(c.section_name)}`:esc(c.section||"—");
async function classList(){
 if(me.role==="admin")return classCatalogPage();
 $("#content").innerHTML=`<div class="panel"><h3>Assigned classes</h3><div class="table-wrap"><table><thead><tr><th>Class</th><th>Course · Section</th><th>Days</th><th>Time</th><th>Students</th><th>Status</th></tr></thead><tbody>${classes.length?classes.map(c=>`<tr><td><b>${esc(c.class_name)}</b><br><span class="muted">${esc(c.class_code)}</span></td><td>${courseSectionText(c)}</td><td>${daysPills(c)}</td><td>${timeText(c)}</td><td>${c.student_count}</td><td><span class="badge ${c.is_active?"active":"inactive"}">${c.is_active?"Active":"Archived"}</span></td></tr>`).join(""):'<tr><td colspan="6">No classes are assigned to you yet.</td></tr>'}</tbody></table></div></div>`;
}
async function classCatalogPage(){
 const [cat,all,users]=await Promise.all([api("/catalog"),api("/classes?all=1"),api("/users"),loadOrg()]);
 const courses=flatCourses(),professors=users.users.filter(u=>u.role==="professor"&&u.is_active);
 const byClass=k=>all.classes.filter(c=>c.catalog_id===k.id);
 const plural=(n,w)=>`${n} ${w}${n===1?"":"s"}`;
 $("#content").innerHTML=`<div class="panel"><h3>Create class</h3><p class="muted" style="margin-top:0">Create the class first, then assign a professor to each section that takes it.</p>
 <form id="classForm" class="row"><label>Class code<input name="code" required maxlength="50" placeholder="e.g. IT101"></label><label>Class name<input name="name" required maxlength="160" placeholder="e.g. Introduction to Computing"></label><label>Subject<input name="subject" maxlength="160" placeholder="Optional"></label><button>Create class</button></form></div>`
 +(cat.catalog.length?cat.catalog.map(k=>{const rows=byClass(k);return `<div class="panel" data-class-panel="${k.id}"><div class="panel-head"><div><h3>${esc(k.name)}</h3><p class="muted">${esc(k.code)}${k.subject?" · "+esc(k.subject):""} · ${plural(rows.length,"section assignment")}</p></div><div class="row end"><button class="secondary" data-edit-catalog="${k.id}">Edit</button><button class="danger" data-delete-catalog="${k.id}">Delete</button></div></div>
 <details class="assign-box"${rows.length?"":" open"}><summary>Assign a professor to a section</summary>
 ${courses.length?"":'<p class="muted">No courses yet. Create departments, courses and sections on the Departments page first.</p>'}
 <form class="row assign-form" data-assign-form="${k.id}">${assignFieldsHtml()}<button>Assign professor</button></form></details>
 <div class="table-wrap"><table><thead><tr><th>Course · Section</th><th>Professor</th><th>Days</th><th>Time</th><th>Students</th><th>Status</th><th>Actions</th></tr></thead><tbody>${rows.length?rows.map(c=>`<tr><td><b>${courseSectionText(c)}</b><br><span class="muted">${esc(c.class_code)}</span></td><td>${esc(c.professor_name)}</td><td>${daysPills(c)}</td><td>${timeText(c)}</td><td>${c.student_count}</td><td><span class="badge ${c.is_active?"active":"inactive"}">${c.is_active?"Active":"Archived"}</span></td><td class="actions"><button data-edit-class="${c.id}">Edit</button> <button class="secondary" data-toggle-class="${c.id}" data-active="${c.is_active?1:0}">${c.is_active?"Archive":"Restore"}</button> <button class="danger" data-delete-class="${c.id}">Delete</button></td></tr>`).join(""):'<tr><td colspan="7">No professors assigned yet.</td></tr>'}</tbody></table></div></div>`;}).join(""):'<div class="panel muted">No classes yet. Create one above.</div>');
 const reload=async()=>{classes=(await api("/classes")).classes;refreshClassSelect();await classCatalogPage();};
 const send=async(url,method,body)=>{try{await api(url,{method,body:body?JSON.stringify(body):undefined});await reload();return true;}catch(err){alert(err.message);return false;}};
 $("#classForm").onsubmit=e=>{e.preventDefault();send("/catalog","POST",Object.fromEntries(new FormData(e.target)));};
 document.querySelectorAll("[data-edit-catalog]").forEach(b=>b.onclick=()=>{const k=cat.catalog.find(x=>x.id===Number(b.dataset.editCatalog));const code=prompt("Class code:",k.code);if(code===null)return;const name=prompt("Class name:",k.name);if(name===null)return;const subject=prompt("Subject (optional):",k.subject||"");if(subject===null)return;send(`/catalog/${k.id}`,"PUT",{code,name,subject});});
 document.querySelectorAll("[data-delete-catalog]").forEach(b=>b.onclick=async()=>{const k=cat.catalog.find(x=>x.id===Number(b.dataset.deleteCatalog));const n=byClass(k).length;
  const pw=await passwordConfirmDialog("Delete class permanently",`This permanently deletes "${k.name}" (${k.code}), its ${plural(n,"professor assignment")}, all enrolled students on them, and ALL attendance records for them.`);
  if(pw===null)return;send(`/catalog/${k.id}`,"DELETE",{password:pw});});
 document.querySelectorAll("[data-assign-form]").forEach(f=>{
  const k=cat.catalog.find(x=>x.id===Number(f.dataset.assignForm));
  wireAssignFields(f,{courses,professors,exclude:new Set(byClass(k).filter(x=>x.section_id).map(x=>x.section_id))});
  f.onsubmit=e=>{e.preventDefault();const x=Object.fromEntries(new FormData(f));if(!x.schedule_days){alert("Select at least one class day.");return;}
   send("/classes","POST",{...x,catalog_id:k.id,section_id:Number(x.section_id),professor_id:Number(x.professor_id)});};
 });
 document.querySelectorAll("[data-toggle-class]").forEach(b=>b.onclick=()=>{const active=b.dataset.active!=="1";if(!confirm(`${active?"Restore":"Archive"} this assignment? Attendance history and enrollments will be preserved.`))return;send(`/classes/${b.dataset.toggleClass}/active-status`,"POST",{active});});
 document.querySelectorAll("[data-delete-class]").forEach(b=>b.onclick=async()=>{const c=all.classes.find(x=>x.id===Number(b.dataset.deleteClass));
  const pw=await passwordConfirmDialog("Delete assignment permanently",`This permanently deletes ${c.class_code} (${c.professor_name}), its ${plural(c.student_count,"enrolled student")}, and ALL attendance records for it.`);
  if(pw===null)return;send(`/classes/${c.id}`,"DELETE",{password:pw});});
 document.querySelectorAll("[data-edit-class]").forEach(b=>b.onclick=async()=>{const c=all.classes.find(x=>x.id===Number(b.dataset.editClass));
  const f=await assignmentEditDialog(c,{courses,professors,siblings:byClass({id:c.catalog_id})});if(!f)return;
  send(`/classes/${c.id}`,"PUT",{...f,section_id:Number(f.section_id),professor_id:Number(f.professor_id)});});
}
let attDate=null;
function excuseDialog(name){return new Promise(resolve=>{
 const dlg=document.createElement("dialog");
 dlg.innerHTML=`<form method="dialog" class="panel" style="min-width:min(460px,88vw)"><h3>Excuse absence</h3><p>${esc(name)}</p>
 <label>Reason (optional)<textarea name="note" rows="3" maxlength="500" placeholder="e.g. Medical certificate, school activity"></textarea></label>
 <div class="row"><button value="cancel" class="secondary" formnovalidate>Cancel</button><button value="ok">Mark as excused</button></div></form>`;
 document.body.appendChild(dlg);const form=dlg.querySelector("form");
 dlg.addEventListener("close",()=>{const out=dlg.returnValue==="ok"?form.note.value.trim():null;dlg.remove();resolve(out);},{once:true});
 dlg.showModal();form.note.focus();});}
async function attendance(){
 if(!requireClass())return;
 const today=localDate();attDate=attDate||today;
 const d=await api(`/attendance?class_id=${activeClass}&date=${attDate}`);
 const monthStart=today.slice(0,8)+"01";
 $("#content").innerHTML=`<div class="panel"><h3>Class attendance</h3><div class="row filter-bar"><label>Date<input type="date" id="attDateInput" value="${esc(d.date)}" max="${today}"></label></div><div class="row"><button id="print">Print report</button><button id="refreshAtt" class="secondary">Refresh</button></div><div class="table-wrap"><table><thead><tr><th>Student No.</th><th>Name</th><th>Course / Section</th><th>Time in</th><th>Status</th><th>Excuse reason</th><th class="no-print">Actions</th></tr></thead><tbody>${d.attendance.length?d.attendance.map(s=>`<tr><td>${esc(s.student_no)}</td><td>${esc(s.full_name)}</td><td>${esc(s.course_section)}</td><td>${s.time_in?new Date(s.time_in).toLocaleTimeString([], {hour:"2-digit",minute:"2-digit",second:"2-digit"}):"—"}</td><td>${badge(s.status)}</td><td>${s.status==="excused"?esc(s.note||"—"):""}</td><td class="actions no-print">${s.status==="absent"?`<button data-excuse="${s.student_id}">Excuse</button>`:s.status==="excused"?`<button class="secondary" data-unexcuse="${s.student_id}">Remove excuse</button>`:""}</td></tr>`).join(""):'<tr><td colspan="7">No students are enrolled in this class yet.</td></tr>'}</tbody></table></div></div>
 <div class="panel no-print"><h3>Export attendance sheet</h3><p class="muted">Downloads an Excel sheet with one row per student and one column per class date. Absences are filled red; present, late and excused cells have no fill.</p>
 <div class="row filter-bar"><label>From<input type="date" id="expFrom" value="${monthStart}" max="${today}"></label><label>To<input type="date" id="expTo" value="${today}" max="${today}"></label><button id="exportExcel">Export attendance sheet (Excel)</button></div></div>`;
 $("#print").onclick=()=>window.print();
 $("#exportExcel").onclick=async()=>{try{
   const from=$("#expFrom").value,to=$("#expTo").value;if(!from||!to)throw Error("Choose the start and end dates.");
   const r=await fetch(`/api/attendance/export.xlsx?class_id=${activeClass}&from=${encodeURIComponent(from)}&to=${encodeURIComponent(to)}`,{credentials:"same-origin"});
   if(!r.ok){const err=await r.json().catch(()=>({}));throw Error(err.error||"Could not export the attendance sheet.");}
   const cd=r.headers.get("content-disposition")||"",m=/filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(cd);
   const blob=await r.blob(),url=URL.createObjectURL(blob),a=document.createElement("a");a.href=url;a.download=m?decodeURIComponent(m[1]):`Attendify_${from}_to_${to}.xlsx`;document.body.appendChild(a);a.click();a.remove();URL.revokeObjectURL(url);toast("Attendance sheet exported.","success");
  }catch(err){alert(err.message);}};
 $("#refreshAtt").onclick=()=>attendance();
 $("#attDateInput").onchange=e=>{attDate=e.target.value||today;attendance();};
 const setStatus=async(student_id,status,note)=>{try{await api("/attendance/status",{method:"PUT",body:JSON.stringify({class_id:activeClass,student_id,date:d.date,status,note})});toast(status==="excused"?"Marked as excused.":"Excuse removed.","success");attendance();}catch(err){alert(err.message);}};
 document.querySelectorAll("[data-excuse]").forEach(b=>b.onclick=async()=>{const s=d.attendance.find(x=>x.student_id===Number(b.dataset.excuse));const note=await excuseDialog(s.full_name);if(note===null)return;setStatus(s.student_id,"excused",note);});
 document.querySelectorAll("[data-unexcuse]").forEach(b=>b.onclick=()=>{const s=d.attendance.find(x=>x.student_id===Number(b.dataset.unexcuse));if(!confirm(`Remove the excuse for ${s.full_name}? They will be marked absent again.`))return;setStatus(s.student_id,"absent","");});
}
async function departmentsPage(){
 await loadOrg();
 if(courseView){if(flatCourses().some(c=>c.id===courseView))return courseDetail(courseView);courseView=null;}
 const total=d=>d.courses.reduce((n,c)=>n+c.student_count,0), plural=(n,w)=>`${n} ${w}${n===1?"":"s"}`;
 $("#content").innerHTML=`<div class="panel"><h3>Create department</h3><form id="deptForm" class="row"><label>Department code<input name="code" required maxlength="30" placeholder="e.g. DCS"></label><label>Department name<input name="name" required maxlength="160" placeholder="e.g. Department of Computer Studies"></label><button>Create department</button></form></div>`
 +(org.length?org.map(d=>`<div class="panel"><div class="panel-head"><div><h3>${esc(d.name)}</h3><p class="muted">${esc(d.code)} · ${plural(d.courses.length,"course")} · ${plural(total(d),"student")}</p></div><div class="row end"><button class="secondary" data-edit-dept="${d.id}">Edit</button><button class="danger" data-delete-dept="${d.id}">Delete</button></div></div>
 <form class="row course-form" data-course-form="${d.id}"><label>Course code<input name="code" required maxlength="30" placeholder="e.g. BSCS"></label><label>Course name<input name="name" required maxlength="160" placeholder="e.g. Computer Science"></label><button>Add course</button></form>
 <div class="table-wrap"><table><thead><tr><th>Code</th><th>Course</th><th>Sections</th><th>Students</th><th>Actions</th></tr></thead><tbody>${d.courses.length?d.courses.map(c=>`<tr><td><b>${esc(c.code)}</b></td><td>${esc(c.name)}</td><td>${c.sections.length?c.sections.map(x=>`<span class="pill">${esc(x.name)}</span>`).join(" "):'<span class="muted">None</span>'}</td><td>${c.student_count}</td><td class="actions"><button data-open-course="${c.id}">Students &amp; sections</button> <button class="secondary" data-edit-course="${c.id}">Edit</button> <button class="danger" data-delete-course="${c.id}">Delete</button></td></tr>`).join(""):'<tr><td colspan="5">No courses in this department yet.</td></tr>'}</tbody></table></div></div>`).join(""):'<div class="panel muted">No departments yet. Create one above, then add its courses.</div>');
 const send=async(url,method,body)=>{try{await api(url,{method,body:body?JSON.stringify(body):undefined});await departmentsPage();return true;}catch(err){alert(err.message);return false;}};
 $("#deptForm").onsubmit=e=>{e.preventDefault();send("/departments","POST",Object.fromEntries(new FormData(e.target)));};
 document.querySelectorAll("[data-course-form]").forEach(f=>f.onsubmit=e=>{e.preventDefault();send("/courses","POST",{...Object.fromEntries(new FormData(f)),department_id:Number(f.dataset.courseForm)});});
 document.querySelectorAll("[data-edit-dept]").forEach(b=>b.onclick=()=>{const d=org.find(x=>x.id===Number(b.dataset.editDept));const code=prompt("Department code:",d.code);if(code===null)return;const name=prompt("Department name:",d.name);if(name===null)return;send(`/departments/${d.id}`,"PUT",{code,name});});
 document.querySelectorAll("[data-delete-dept]").forEach(b=>b.onclick=()=>{if(!confirm("Delete this department? Only departments with no courses can be deleted."))return;send(`/departments/${b.dataset.deleteDept}`,"DELETE");});
 document.querySelectorAll("[data-open-course]").forEach(b=>b.onclick=()=>{courseView=Number(b.dataset.openCourse);courseSectionFilter="";departmentsPage();});
 document.querySelectorAll("[data-edit-course]").forEach(b=>b.onclick=()=>{const c=flatCourses().find(x=>x.id===Number(b.dataset.editCourse));const code=prompt("Course code:",c.code);if(code===null)return;const name=prompt("Course name:",c.name);if(name===null)return;send(`/courses/${c.id}`,"PUT",{code,name});});
 document.querySelectorAll("[data-delete-course]").forEach(b=>b.onclick=()=>{if(!confirm("Delete this course? Only courses with no sections and no students can be deleted."))return;send(`/courses/${b.dataset.deleteCourse}`,"DELETE");});
}
async function courseDetail(id){
 const course=flatCourses().find(c=>c.id===id);
 const p=new URLSearchParams({course_id:String(id)});if(courseSectionFilter)p.set("section_id",courseSectionFilter);
 const [list,free]=await Promise.all([api("/students?"+p.toString()),api("/students?course_id=none")]);
 const secOpts=course.sections.map(x=>`<option value="${x.id}">${esc(x.name)}</option>`).join("");
 const unassigned=free.students;
 const freeOpts=(term="")=>{const q=term.trim().toLowerCase();const f=unassigned.filter(s=>`${s.student_no} ${s.full_name}`.toLowerCase().includes(q));return f.length?f.map(s=>`<option value="${s.id}">${esc(s.student_no)} — ${esc(s.full_name)}</option>`).join(""):`<option value="">${unassigned.length?"No matching student":"Every active student already has a course"}</option>`;};
 $("#content").innerHTML=`<div class="panel"><button class="secondary" id="backDepts">← Back to departments</button><h3 style="margin-top:16px">${esc(course.code)} — ${esc(course.name)}</h3><p class="muted" style="margin:0">${esc(course.department_name)} · ${course.student_count} active student${course.student_count===1?"":"s"}</p></div>
 <div class="panel"><h3>Sections</h3><form id="sectionForm" class="row"><label>New section name<input name="name" required maxlength="60" placeholder="e.g. 1-A or Block 2"></label><button>Add section</button></form>
 <div class="table-wrap"><table><thead><tr><th>Section</th><th>Students</th><th>Actions</th></tr></thead><tbody>${course.sections.length?course.sections.map(x=>`<tr><td><b>${esc(x.name)}</b></td><td>${x.student_count}</td><td class="actions"><button data-filter-section="${x.id}">View students</button> <button class="secondary" data-rename-section="${x.id}">Rename</button> <button class="danger" data-delete-section="${x.id}">Delete</button></td></tr>`).join(""):'<tr><td colspan="3">No sections yet. Add one above.</td></tr>'}</tbody></table></div></div>
 <div class="panel"><h3>Add an existing student to ${esc(course.code)}</h3><p class="muted">For students registered before courses existed. New students are assigned a course when they are registered on the Students page.</p>
 <form id="addToCourse" class="row"><label>Search student<input id="freeSearch" type="search" placeholder="Name or student number"></label><label>Student<select name="student_id" id="freeSel" required>${freeOpts()}</select></label><label>Section<select name="section_id"><option value="">No section</option>${secOpts}</select></label><button ${unassigned.length?"":"disabled"}>Add to course</button></form></div>
 <div class="panel"><h3>Students in ${esc(course.code)}</h3><div class="row filter-bar"><label>Section<select id="secFilter"><option value="">All sections</option><option value="none">No section</option>${secOpts}</select></label></div>
 <div class="table-wrap"><table><thead><tr><th>Student No.</th><th>Name</th><th>Section</th><th>RFID UID</th><th>Action</th></tr></thead><tbody>${list.students.length?list.students.map(s=>`<tr><td>${esc(s.student_no)}</td><td>${esc(s.full_name)}</td><td>${esc(s.section_name||"—")}</td><td>${esc(s.rfid_uid||"Not assigned")}</td><td class="actions"><button class="danger" data-remove-from-course="${s.id}">Remove from course</button></td></tr>`).join(""):'<tr><td colspan="5">No students enrolled here yet.</td></tr>'}</tbody></table></div></div>`;
 $("#secFilter").value=courseSectionFilter;
 const refresh=()=>departmentsPage();
 const send=async(url,method,body)=>{try{await api(url,{method,body:body?JSON.stringify(body):undefined});await refresh();}catch(err){alert(err.message);}};
 $("#backDepts").onclick=()=>{courseView=null;departmentsPage();};
 $("#secFilter").onchange=e=>{courseSectionFilter=e.target.value;refresh();};
 $("#freeSearch").oninput=e=>{$("#freeSel").innerHTML=freeOpts(e.target.value);};
 $("#sectionForm").onsubmit=e=>{e.preventDefault();send("/sections","POST",{course_id:id,name:new FormData(e.target).get("name")});};
 $("#addToCourse").onsubmit=e=>{e.preventDefault();const f=new FormData(e.target),sid=Number(f.get("student_id"));if(!sid)return;send(`/students/${sid}/course`,"POST",{course_id:id,section_id:f.get("section_id")?Number(f.get("section_id")):null});};
 document.querySelectorAll("[data-filter-section]").forEach(b=>b.onclick=()=>{courseSectionFilter=b.dataset.filterSection;refresh();});
 document.querySelectorAll("[data-rename-section]").forEach(b=>b.onclick=()=>{const x=course.sections.find(v=>v.id===Number(b.dataset.renameSection));const name=prompt("Section name:",x.name);if(name===null)return;send(`/sections/${x.id}`,"PUT",{name});});
 document.querySelectorAll("[data-delete-section]").forEach(b=>b.onclick=()=>{if(!confirm("Delete this section? Only sections with no students can be deleted."))return;send(`/sections/${b.dataset.deleteSection}`,"DELETE");});
 document.querySelectorAll("[data-remove-from-course]").forEach(b=>b.onclick=()=>{const s=list.students.find(v=>v.id===Number(b.dataset.removeFromCourse));if(!confirm(`Remove ${s?s.full_name:"this student"} from this course? Their profile, RFID card, class enrollments and attendance are kept.`))return;send(`/students/${s.id}/course`,"POST",{course_id:null,section_id:null});});
}
init();
