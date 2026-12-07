(() => {
  const $ = id => document.getElementById(id);
  const fallback = 'http://127.0.0.1:8000';
  const API = (window.NPMU_API_BASE || new URLSearchParams(location.search).get('api') || (location.port === '8000' ? '' : fallback)).replace(/\/$/, '');
  const accessKey = () => sessionStorage.getItem('npmuApiKey') || '';
  let keyPromptPromise = null;
  async function request(path, options = {}) {
    const send = key => {
      const headers = new Headers(options.headers || {});
      if (key) headers.set('Authorization', `Bearer ${key}`);
      return fetch(`${API}${path}`, {...options, headers});
    };
    let response = await send(accessKey());
    if (response.status === 401) {
      if (!keyPromptPromise) {
        keyPromptPromise = Promise.resolve(prompt('Enter the NPMU access key to continue:'))
          .then(key => { if (key) sessionStorage.setItem('npmuApiKey', key.trim()); return key?.trim() || ''; })
          .finally(() => { keyPromptPromise = null; });
      }
      const key = await keyPromptPromise;
      if (key) {
        response = await send(accessKey());
      }
    }
    return response;
  }
  const state = {parameters: [], datasets: [], history: [], selectedPrediction: null, trainFiles: [], testFile: null, preview: {}};
  const labels = {healthy:'Healthy', lubrication_best:'Best_Lubrication', lubrication_fault:'Lubrication_Fault', bearing_best:'Bearing_Best', bearing_fault:'Bearing_Fault', looseness_best:'Looseness_Best', looseness_fault:'Looseness_Fault', lubrication_looseness:'Lubrication_Looseness', lubrication_bearing:'Lubrication_Bearing', bearing_looseness:'Bearing_Looseness', all_faults:'Combined_Fault'};
  const escape = value => String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
  function toast(message) {
    const node = $('toast'); if (!node) return;
    node.textContent = message; node.classList.add('show'); clearTimeout(toast.timer); toast.timer = setTimeout(() => node.classList.remove('show'), 3500);
  }
  async function api(path, options = {}) {
    let response;
    try { response = await request(path, options); }
    catch (_) { throw new Error(`NPMU API is offline at ${API || location.origin}. Start it with .\\run_npmu.ps1 from the project folder, then reload. For hosted sites configure ?api=https://your-api.example.`); }
    const type = response.headers.get('content-type') || '';
    const data = type.includes('application/json') ? await response.json() : await response.text();
    if (!response.ok) throw new Error(typeof data === 'object' ? (data.detail || `Request failed (${response.status})`) : `Request failed (${response.status})`);
    return data;
  }
  async function downloadReportFile(reportId) {
    const response=await request(`/api/reports/${encodeURIComponent(reportId)}/download`);
    if (!response.ok) {
      const type=response.headers.get('content-type')||'';
      const data=type.includes('application/json')?await response.json():await response.text();
      throw new Error(typeof data==='object'?(data.detail||`Report failed (${response.status})`):data||`Report failed (${response.status})`);
    }
    const blob=await response.blob();
    const url=URL.createObjectURL(blob);
    const link=document.createElement('a');
    link.href=url; link.download=`npmu_report_${reportId}.pdf`;
    document.body.appendChild(link); link.click(); link.remove();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  const paramId = id => $(id)?.value || state.parameters.find(p => p.enabled)?.id || '';
  function busy(button, label) { if (!button) return () => {}; const old = button.textContent; button.disabled = true; button.textContent = label; return () => { button.disabled = false; button.textContent = old; }; }
  function activeParameters() { return state.parameters.filter(p => p.enabled); }
  function paintSelect(id, rows, prompt, value = '') {
    const node = $(id); if (!node) return;
    node.innerHTML = `<option value="">${escape(prompt)}</option>` + rows.map(x => `<option value="${escape(x.id)}">${escape(x.name)}</option>`).join('');
    if (rows.some(x => x.id === value)) node.value = value;
  }
  function renderParameters() {
    const enabled = activeParameters();
    const selectedTrain = $('trainingParameter')?.value || enabled[0]?.id || '';
    const selectedAnalysis = $('analysisParameter')?.value || selectedTrain;
    paintSelect('trainingParameter', enabled, 'Select monitoring parameter', selectedTrain);
    paintSelect('analysisParameter', enabled, 'Select monitoring parameter', selectedAnalysis);
    const rows = $('parameterAdminRows');
    if (rows) rows.innerHTML = state.parameters.map(p => `<div class="rule"><span class="rule-ico">${p.enabled ? '●' : '○'}</span><div style="flex:1"><b>${escape(p.name)} · ${p.enabled ? 'Active' : 'Disabled'}</b><p>${escape(p.description || 'No description')}</p></div><button class="btn small" data-parameter-status="${escape(p.id)}" data-enabled="${!p.enabled}">${p.enabled ? 'Disable' : 'Enable'}</button></div>`).join('') || '<div class="help">No monitoring parameters registered.</div>';
    rows?.querySelectorAll('[data-parameter-status]').forEach(button => button.addEventListener('click', async () => {
      const done = busy(button, 'Saving…');
      try { await api(`/api/parameters/${encodeURIComponent(button.dataset.parameterStatus)}/status`, {method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({enabled:button.dataset.enabled === 'true'})}); await refresh(); toast('Parameter status saved; its data is preserved.'); }
      catch (error) { toast(error.message); } finally { done(); }
    }));
  }
  function renderDatasets() {
    const rows = $('trainingRows'); if (!rows) return;
    const filtered = state.datasets.filter(d => d.parameter_id === paramId('trainingParameter'));
    $('trainingEmpty')?.classList.toggle('hidden', filtered.length > 0);
    const labelsFor = d => d.label_override || (d.labels || []).join(', ') || (d.labelled ? 'Labelled in file' : 'Unlabelled');
    rows.innerHTML = filtered.map(d => `<tr><td><b>${escape(d.filename)}</b></td><td>${escape(labelsFor(d))}</td><td>${d.row_count}</td><td>${d.valid_rows}</td><td>${d.rejected_rows}</td><td><button class="btn danger small" data-dataset-delete="${escape(d.id)}">Remove</button></td></tr>`).join('');
    rows.querySelectorAll('[data-dataset-delete]').forEach(b => b.addEventListener('click', async () => { if (!confirm('Remove this dataset and its stored source file?')) return; try { await api(`/api/datasets/${b.dataset.datasetDelete}`,{method:'DELETE'}); await refresh(); toast('Dataset removed.'); } catch(e) { toast(e.message); } }));
    if ($('tableSub')) $('tableSub').textContent = `${filtered.length} backend dataset${filtered.length === 1 ? '' : 's'} for the selected parameter`;
    if ($('statSamples')) $('statSamples').textContent = filtered.reduce((sum,d) => sum + (d.labelled ? 1 : 0),0);
    if ($('statSamplesFoot')) $('statSamplesFoot').textContent = `${filtered.length} imported recording(s); labelled recordings are used for automatic matching`;
    if ($('statClasses')) $('statClasses').textContent = new Set(filtered.flatMap(d => d.labels || (d.label_override ? [d.label_override] : []))).size;
    if ($('statReady')) $('statReady').textContent = new Set(filtered.flatMap(d => d.labels || (d.label_override ? [d.label_override] : []))).size >= 2 ? 'Ready to compare' : 'Add labelled conditions';
    if ($('statReadyFoot')) $('statReadyFoot').textContent = 'Analysis compares saved labelled recordings automatically';
    const classNames = [...new Set(filtered.flatMap(d => d.labels || (d.label_override ? [d.label_override] : [])))];
    if ($('classBars')) $('classBars').innerHTML = classNames.map(name => `<div><div class="bar-label"><span>${escape(name)}</span><span>${filtered.filter(d => (d.labels || [d.label_override]).includes(name)).length} recording(s)</span></div><div class="track"><div class="fill" style="width:100%"></div></div></div>`).join('') || '<div class="help">No labelled references yet.</div>';
  }
  function renderHistory() {
    const rows = $('analysisRows'); if (!rows) return;
    $('analysisEmpty')?.classList.toggle('hidden', state.history.length > 0);
    rows.innerHTML = state.history.slice(0,30).map(p => `<tr><td><b>${escape(p.filename)}</b></td><td>${escape(p.condition)}</td><td>${p.rejected ? 'Unrecognized' : 'Matched'}${p.metadata?.similarity_indicator == null ? '' : ` · ${Math.round(p.metadata.similarity_indicator)}% reference match`}</td><td>${escape(p.metadata?.engine_profile_status || '—')}</td><td>${new Date(p.created_at).toLocaleString()}</td><td><button class="btn small" data-report-download="${escape(p.id)}">Download PDF</button></td></tr>`).join('');
    rows.querySelectorAll('[data-report-download]').forEach(button=>button.addEventListener('click',async()=>{const done=busy(button,'Preparing…');try{await downloadReportFile(button.dataset.reportDownload);toast('PDF report download started.');}catch(error){toast(error.message);}finally{done();}}));
    if ($('statAnalyses')) $('statAnalyses').textContent = state.history.length;
  }
  async function refresh() {
    try {
      const [health, params, datasets, history] = await Promise.all([
        api('/api/health'), api('/api/parameters'), api('/api/datasets'), api('/api/predictions/history')
      ]);
      state.parameters=params; state.datasets=datasets; state.history=history;
      $('apiStatus').innerHTML = `<span style="color:var(--green)">●</span> API ${escape(health.status)} · database ${escape(health.database)}`;
      renderParameters(); renderDatasets(); renderHistory();
      $('sideStatus').textContent = 'Backend connected'; $('sideHint').textContent = `${datasets.length} saved recording(s) · ${history.length} analysis record(s)`; $('sideDot').style.background = 'var(--green)';
    } catch (error) {
      $('apiStatus').innerHTML = '<span style="color:var(--red)">●</span> Backend unavailable';
      $('sideStatus').textContent = 'Backend unavailable'; $('sideHint').textContent = error.message; $('sideDot').style.background = 'var(--red)'; const apiHelp=$('apiHelpText'); if(apiHelp){apiHelp.textContent=error.message; $('apiHelp').hidden=false;}
    }
  }
  async function previewFile(file, target) {
    const form = new FormData(); form.append('file', file);
    const result = await api('/api/datasets/preview',{method:'POST',body:form});
    state.preview[target] = result;
    const features = result.features || {};
    const grid = target === 'train' ? $('trainPreviewGrid') : $('testPreviewGrid');
    const panel = target === 'train' ? $('trainPreview') : $('testPreview');
    const values = [['Valid rows',result.valid_rows],['Rejected rows',result.rejected_rows],['Duplicates',result.duplicate_rows],['Vibration RMS',features.magnitude_rms],['Temperature max',features.temperature_max],['Sample rate Hz',features.sample_rate_hz ?? 'Unknown']];
    if (grid) grid.innerHTML = values.map(([label,value]) => `<div class="preview-item"><small>${escape(label)}</small><b>${typeof value === 'number' ? value.toFixed(3) : escape(value ?? '—')}</b></div>`).join('');
    panel?.classList.add('show');
    if (target === 'test' && $('featureSnapshot')) $('featureSnapshot').innerHTML = values.slice(0,5).map(([label,value])=>`<div class="mini-metric"><b>${escape(label)}</b><span>${escape(value ?? '—')}</span></div>`).join('');
    return result;
  }
  async function queueRecordings(inputId, fileList) {
    const files = [...(fileList || [])];
    const isTrain = inputId === 'trainFile';
    const target = isTrain ? 'train' : 'test';
    if (isTrain) state.trainFiles = files; else state.testFile = files[0] || null;
    const nameNode = $(isTrain ? 'trainFileName' : 'testFileName');
    if (nameNode) nameNode.textContent = files.map(f=>f.name).join(', ') || 'No file selected';
    if (!files.length) return;
    try {
      for (const file of files) await previewFile(file,target);
      toast(isTrain ? `${files.length} file(s) checked. Click “Save recordings to training data” to store them.` : 'File checked. Click “Screen signal & analyse” to run screening.');
    } catch(error) {
      toast(error.message);
      if ($(inputId)) $(inputId).value='';
      if (isTrain) state.trainFiles=[]; else state.testFile=null;
      if (nameNode) nameNode.textContent='No file selected';
    }
  }
  document.addEventListener('change', event => {
    if (!['trainFile','testFile'].includes(event.target?.id)) return;
    event.stopImmediatePropagation();
    queueRecordings(event.target.id,event.target.files);
  }, true);
  // Prevent the browser's default behavior of navigating to or downloading a dropped file.
  document.addEventListener('dragover', event => {
    if (event.dataTransfer?.types?.includes('Files')) event.preventDefault();
  });
  document.addEventListener('drop', event => {
    if (event.dataTransfer?.files?.length) event.preventDefault();
  });
  for (const [zoneId,inputId] of [['trainDrop','trainFile'],['testDrop','testFile']]) {
    const zone=$(zoneId);
    if (!zone) continue;
    zone.addEventListener('dragenter', event => { event.preventDefault(); zone.classList.add('dragover'); });
    zone.addEventListener('dragover', event => { event.preventDefault(); zone.classList.add('dragover'); });
    zone.addEventListener('dragleave', event => { if (!zone.contains(event.relatedTarget)) zone.classList.remove('dragover'); });
    zone.addEventListener('drop', event => {
      event.preventDefault(); event.stopPropagation(); zone.classList.remove('dragover');
      const files=[...(event.dataTransfer?.files || [])];
      if (inputId==='testFile' && files.length>1) files.splice(1);
      queueRecordings(inputId,files);
    });
  }
  document.addEventListener('click', event => {
    const button=event.target.closest('button'); if (!button) return;
    const handled=['addTrainingBtn','analyzeBtn','pdfReportBtn','createParameterBtn','exportBtn','clearDatasetBtn','resetTrainBtn','resetTestBtn'].includes(button.id);
    if (!handled) return;
    event.stopImmediatePropagation(); event.preventDefault();
    (async () => {
      const done=busy(button, button.id==='analyzeBtn'?'Comparing recordings…':button.id==='addTrainingBtn'?'Uploading…':'Saving…');
      try {
        if (button.id === 'addTrainingBtn') {
          if (!state.trainFiles.length) throw new Error('Choose one or more files first.');
          const parameter=paramId('trainingParameter'); if (!parameter) throw new Error('Enable a monitoring parameter first.');
          let uploaded=0;const failures=[];
          for (const file of state.trainFiles) {
            const body=new FormData(); body.append('parameter_id',parameter); body.append('file',file);
            const label=labels[$('trainLabel')?.value] || '';
            if (label) body.append('confirmed_label',label);
            try { await api('/api/datasets/upload',{method:'POST',body}); uploaded++; }
            catch(error) { failures.push(`${file.name}: ${error.message}`); }
          }
          state.trainFiles=[]; $('trainFile').value=''; $('trainFileName').textContent='No file selected'; $('trainPreview').classList.remove('show');
          await refresh(); toast(failures.length ? `${uploaded} stored; ${failures.length} rejected: ${failures.join(' · ')}` : `${uploaded} recording(s) stored by the backend. Unlabelled data stays out of training.`);
        } else if (button.id === 'analyzeBtn') {
          if (!state.testFile) throw new Error('Choose a recording first.');
          const parameter=paramId('analysisParameter'); if (!parameter) throw new Error('Enable a monitoring parameter first.');
          const body=new FormData(); body.append('parameter_id',parameter); body.append('file',state.testFile);
          const photo=$('vehiclePhoto')?.files?.[0]; if(photo) body.append('vehicle_photo',photo);
          body.append('vehicle_number',$('vehicleNo')?.value.trim() || '');body.append('owner_name',$('ownerName')?.value.trim() || '');body.append('vehicle_model',$('vehicleModel')?.value.trim() || '');
          const result=await api('/api/predictions/analyze',{method:'POST',body}); state.selectedPrediction=result.id;
          const isUnknownSignal=result.engine_profile_status==='out_of_domain_signal';
          const needsLabelledReferences=result.engine_profile_status==='insufficient_labelled_references';
          $('resultStatus').textContent=isUnknownSignal?'Unrecognized data':needsLabelledReferences?'Add labelled conditions':result.rejected?'Review analysis':'Condition matched';
          $('analysisResult').className='resultbox';
          const nearestCondition=result.closest_reference_condition?`<div class="mini-metric"><b>Closest trained condition</b><span>${escape(result.closest_reference_condition)}</span></div>`:'';
          const reference=result.closest_reference_recording?`<div class="mini-metric"><b>Closest reference recording</b><span>${escape(result.closest_reference_recording)}</span></div>`:'';
          const similarity=result.similarity_indicator==null?'':`<div class="mini-metric"><b>Similarity to closest trained reference</b><span>${Number(result.similarity_indicator).toFixed(1)}% (relative score, not probability)</span></div>`;
          const referenceHelp=needsLabelledReferences?'<br>Save confirmed recordings for at least two conditions in Training Data. Analysis will compare them automatically.':'';
          $('analysisResult').innerHTML=`<div class="result-kicker">Training Data match: ${escape(result.engine_profile_status || 'not screened')}</div><div class="result-class">${escape(result.condition)}</div><div class="result-desc">${result.fault_diagnosis_performed ? 'Condition matched to a labelled recording' : 'Condition could not be identified'}</div><div class="callout"><strong>${escape(result.rejection_reason || 'Review this preliminary output')}</strong><br>Compared with labelled Training Data recordings.${referenceHelp}</div>${nearestCondition}${reference}${similarity}${result.anomaly_score == null ? '' : `<div class="mini-metric"><b>Reference distance</b><span>${Number(result.anomaly_score).toFixed(4)}</span></div>`}`;
          $('pdfReportBtn').disabled=false; await refresh(); toast(isUnknownSignal?`${result.condition}: ${result.rejection_reason}`:needsLabelledReferences?result.rejection_reason:'Matched against saved labelled recordings.');
        } else if (button.id === 'pdfReportBtn') {
          if (!state.selectedPrediction) throw new Error('Analyse a recording first.');
          await downloadReportFile(state.selectedPrediction); toast('PDF report download started.');
        } else if (button.id === 'resetTrainBtn') {
          state.trainFiles=[];$('trainFile').value='';$('trainFileName').textContent='No file selected';$('trainPreview').classList.remove('show');
        } else if (button.id === 'resetTestBtn') {
          state.testFile=null;$('testFile').value='';$('testFileName').textContent='No file selected';$('testPreview').classList.remove('show');$('pdfReportBtn').disabled=true;state.selectedPrediction=null;$('vehiclePhoto').value='';if($('vehiclePhotoImage').dataset.objectUrl)URL.revokeObjectURL($('vehiclePhotoImage').dataset.objectUrl);$('vehiclePhotoPreview').style.display='none';$('vehiclePhotoImage').removeAttribute('src');
          $('resultStatus').textContent='Waiting for sample';$('analysisResult').className='resultbox empty';$('analysisResult').innerHTML='<div class="empty-inner"><div class="bigico">⌁</div><b>Ready for a vibration capture</b><p>Choose a recording, then screen it against the Training Data engine baseline.</p></div>';
        } else if (button.id === 'createParameterBtn') {
          const name=$('newParameterName').value.trim(); if (!name) throw new Error('Enter a parameter name.');
          await api('/api/parameters',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name,description:$('newParameterDescription').value.trim()})});
          $('newParameterName').value='';$('newParameterDescription').value='';await refresh();toast('Parameter created. Save labelled Best and Fault recordings to enable automatic comparison.');
        } else if (button.id === 'clearDatasetBtn') {
          const targets=state.datasets.filter(d=>d.parameter_id===paramId('trainingParameter'));
          if (!targets.length) throw new Error('No datasets are stored for the selected parameter.');
          if (!confirm(`Remove ${targets.length} selected-parameter dataset(s) and their files?`)) return;
          for (const d of targets) await api(`/api/datasets/${d.id}`,{method:'DELETE'});
          await refresh();toast('Selected parameter datasets removed.');
        } else if (button.id === 'exportBtn') {
          const exportData={created_at:new Date().toISOString(),datasets:state.datasets,history:state.history};
          const blob=new Blob([JSON.stringify(exportData,null,2)],{type:'application/json'});const link=document.createElement('a');link.href=URL.createObjectURL(blob);link.download='npmu_backend_export.json';link.click();URL.revokeObjectURL(link.href);
        }
      } catch(error) {
        if(button.id==='analyzeBtn') { $('resultStatus').textContent='Analysis failed'; $('analysisResult').className='resultbox'; $('analysisResult').innerHTML=`<div class="result-kicker">Screening error</div><div class="result-class">Could not analyse this recording</div><div class="callout">${escape(error.message)}</div>`; $('pdfReportBtn').disabled=true; state.selectedPrediction=null; }
        toast(error.message);
      }
      finally { done(); }
    })();
  }, true);
  function invalidateReportForChangedVehicleDetails() {
    if (!state.selectedPrediction) return;
    state.selectedPrediction=null;
    $('pdfReportBtn').disabled=true;
    $('resultStatus').textContent='Details changed — analyse again';
    toast('Vehicle details or photo changed. Analyse again so the PDF includes the latest details.');
  }
  document.addEventListener('input', event => {
    if (['vehicleNo','ownerName','vehicleModel'].includes(event.target?.id)) invalidateReportForChangedVehicleDetails();
  }, true);
  document.addEventListener('change', event => {
    if (event.target?.id==='vehiclePhoto') {
      const f=event.target.files?.[0]; const preview=$('vehiclePhotoPreview'); const image=$('vehiclePhotoImage');
      if(f){ if(image.dataset.objectUrl) URL.revokeObjectURL(image.dataset.objectUrl); image.dataset.objectUrl=URL.createObjectURL(f); image.src=image.dataset.objectUrl; preview.style.display='block'; }
      else { preview.style.display='none'; image.removeAttribute('src'); }
      invalidateReportForChangedVehicleDetails();
    }
    if (['trainingParameter','analysisParameter'].includes(event.target?.id)) renderDatasets();
  }, true);
  refresh();
})();
