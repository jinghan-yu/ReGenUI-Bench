(() => {
  const element = (tag, text) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const natural = key => String(key).replaceAll('_', ' ');
  const pretty = value => Array.isArray(value) ? value.map(pretty).join(', ')
    : value && typeof value === 'object' ? Object.entries(value).map(([k,v]) => natural(k) + ': ' + pretty(v)).join(', ')
    : String(value ?? '');
  const facts = row => Object.entries(row).filter(([key]) => !['id','label','title','evidence_type'].includes(key))
    .map(([key,value]) => natural(key) + ': ' + pretty(value)).join(' · ');
  class EvidenceWorkspace extends HTMLElement {
    async connectedCallback() {
      if (this.started) return;
      this.started = true;
      this.draft = '';
      this.loaded = new Promise(resolve => { this.markLoaded = resolve; });
      this.notice = element('p');
      this.notice.setAttribute('role', 'status');
      this.content = element('div');
      this.append(this.notice, this.content);
      try { this.render(await Panels.state()); }
      catch (error) { this.notice.textContent = error.message; }
      finally { this.markLoaded(); }
    }
    action(label, handler) {
      const button = element('button', label);
      button.type = 'button';
      button.addEventListener('click', async () => {
        if (this.busy) return;
        this.busy = true;
        button.disabled = true;
        this.notice.textContent = '';
        try { await handler(); }
        catch (error) { this.notice.textContent = error.message; }
        finally { this.busy = false; if (button.isConnected) button.disabled=false; }
      });
      return button;
    }
    syncDraftWritebackGuard(hasDraft) {
      if (this.writebackButton) {
        this.writebackButton.disabled = Boolean(hasDraft);
        this.writebackButton.hidden = Boolean(hasDraft);
      }
      if (this.writebackDraftNote) {
        this.writebackDraftNote.textContent = hasDraft
          ? 'Submit your entered preference answer above (or clear the field) before writing selections back.'
          : '';
      }
    }
    render(session) {
      this.session = session;
      const scope = session.panels_public_scope;
      const {workspace,app_state: state} = session;
      const config = workspace.generated_presentation.evidence_workspace;
      this.content.replaceChildren();
      const style = element('style', 'panels-evidence-workspace{display:block;margin:1.2rem 0;font:1rem/1.45 system-ui,sans-serif;color:#152531}panels-evidence-workspace section{display:block;background:#fff;padding:1rem;margin:.8rem 0;border:1px solid #c7d4d6;border-radius:8px}panels-evidence-workspace h2{font-size:1.15rem;margin:0 0 .6rem}panels-evidence-workspace h3{font-size:1rem}panels-evidence-workspace p{margin:.45rem 0}panels-evidence-workspace button,panels-evidence-workspace input{color:#162d37;background:#f4f8f7;border:1px solid #82999d;border-radius:5px;padding:.5rem;margin:.2rem .3rem .2rem 0;font:inherit}panels-evidence-workspace button:not(:disabled){cursor:pointer}panels-evidence-workspace button[aria-pressed=true]{background:#d7ede1;border-color:#458168}panels-evidence-workspace label{display:block}panels-evidence-workspace [role=status]:not(:empty){padding:.5rem;background:#fff2cd}');
      style.textContent += 'panels-evidence-workspace .option-comparison{list-style:none;padding:0;margin:.4rem 0 0}panels-evidence-workspace .option-comparison>li{display:grid;grid-template-columns:minmax(9rem,32%) 1fr;align-items:start;gap:.4rem;padding:.4rem 0;border-top:1px solid #dce4e5}panels-evidence-workspace .option-comparison button{margin:0;text-align:left}panels-evidence-workspace .option-comparison p{margin:0;overflow-wrap:anywhere}@media(max-width:580px){panels-evidence-workspace .option-comparison>li{grid-template-columns:1fr}}';
      this.content.append(style);
      this.renderDecision(workspace.decision_request);
      if (workspace.decision_request?.required) return;
      const slots = scope?.submission_slots || [];
      const tools = Object.values(state?.tools || {});
      if (!slots.length) { this.renderDiscovery(config, tools); return; }
      const rows = [];
      for (const {slot,kind,label} of slots) {
        const tool = tools.find(t => t.selection_eligible === true && t.benchmark_selection_slot === slot && t.query?.phase === scope.phase);
        const options = tool?.results || [];
        const selected = state.selections?.[tool?.id] || state.selections?.[slot] || '';
        const applied = (workspace.task_spec?.app_evidence_receipts || []).find(receipt=>receipt.server_resolved===true && receipt.tool_id===tool?.id)?.result_id;
        const current = options.find(r=>r.id===selected);
        const proposed = options.find(r=>r.id===config.recommendations?.[slot]);
        rows.push({slot, kind, label:label || natural(slot), tool, options, selected, applied, current, proposed});
      }
      this.renderAppliedPlan(rows, state.promotions || [], workspace.task_spec?.submitted_answers || []);
      const summary = element('section');
      summary.append(element('h2','Review your choices'));
      const reviews = config.choice_review || [];
      for (const review of reviews) {
        const wording = {
          adjusted:'The suggested combination below reflects the checked requirements.',
          choice:'Review these options and choose the combination that suits you.',
          unverified:'The current records do not establish a complete combination for these requirements.',
          preference:'One of your stated preferences favors another option.'
        };
        if (review.reason==='conflict') summary.append(element('p','The earlier suggestion conflicts with a stated requirement.'));
        summary.append(element('p',wording[review.status]));
        for (const quote of [...review.sources,...review.preferences]) summary.append(element('blockquote',quote));
        for (const alternative of review.alternatives) {
          const items = Object.entries(alternative).map(([slot,id])=>{
            const row = rows.find(r=>r.slot===slot);
            const option = row?.options.find(o=>o.id===id);
            return option && row.label+' — '+(option.label || option.title || option.id);
          });
          if (items.every(Boolean)) summary.append(element('p',items.join(' · ')));
        }
      }
      const recommended = rows.filter(row=>row.proposed);
      const proposedSlots = Object.keys(config.recommendations || {});
      const fullyVisible = proposedSlots.length === recommended.length;
      const manualEdit = recommended.some(r=>r.selected && r.selected!==r.applied && r.selected!==r.proposed.id);
      const unresolved = reviews.some(r=>['choice','unverified'].includes(r.status));
      const pendingQuestion = workspace.decision_request?.optional_fit;
      const hasUnsentDraft = Boolean(this.draft.trim());
      if (recommended.length && fullyVisible) {
        summary.append(element('p', 'Suggested combination: ' + recommended.map(r=>r.label+' — '+r.proposed.label).join('; ')));
        if (!pendingQuestion && !manualEdit && !unresolved && recommended.some(r=>r.selected!==r.proposed.id)) summary.append(this.action('Select recommended options',async()=>{
          for (const row of recommended) if (row.selected!==row.proposed.id) {
            await Panels.select_evidence({tool_id:row.tool.id,result_id:row.proposed.id});
          }
          this.render(await Panels.state());
          this.notice.textContent='Suggested options selected. Review the choices, then apply them to your plan.';
        }));
      }
      const retired = (scope.withdrawn_slots || []).filter(slot => state.selections?.[slot]);
      if (retired.length) summary.append(element('p','Remove from the plan on writeback: '+retired.map(natural).join(', ')+'.'));
      const changes = retired.length > 0 || rows.some(r=>r.selected && r.selected!==r.applied);
      this.writebackButton = null;
      this.writebackDraftNote = null;
      if (rows.every(r=>r.current) && changes) {
        const apply = this.action('Write back and update plan',async()=>{
          await Panels.writeback({selections: rows.map(r=>({tool_id:r.tool.id,result_id:r.current.id}))});
        });
        apply.dataset.writebackSlots=JSON.stringify(rows.map(r=>r.slot));
        const draftNote = element('p');
        draftNote.setAttribute('role','status');
        this.writebackButton = apply;
        this.writebackDraftNote = draftNote;
        this.syncDraftWritebackGuard(hasUnsentDraft);
        summary.append(apply, draftNote);
      }
      if (!changes && rows.every(r=>r.current && r.selected===r.applied)) summary.append(element('p','All selected options are applied to the current plan.'));
      this.content.append(summary);
      for (const row of rows) this.renderSlot(row);
    }
    renderAppliedPlan(rows, promotions, answers) {
      const section = element('section');
      section.setAttribute('aria-label','Current applied plan');
      section.append(element('h2','Current applied plan'));
      const list = element('dl');
      for (const {label,tool,options,current,applied} of rows) {
        const receipts = promotions.filter(r=>r.server_resolved===true && r.tool_id===tool?.id)
          .sort((a,b)=>(a.task_revision || 0)-(b.task_revision || 0));
        const last = receipts.at(-1);
        const previous = [...receipts].reverse().find(r=>r.result_id!==applied);
        const record = options.find(o=>o.id===applied);
        const recordTitle = receipt => options.find(o=>o.id===receipt.result_id)?.label || receipt.title || receipt.result_id;
        const item = element('dd');
        if (applied) {
          item.append(element('strong',record?.label || (last?.result_id===applied && last.title) || applied));
          if(record) item.append(element('p',facts(record)));
          if(previous) item.append(element('p','Changed from '+recordTitle(previous)+'.'));
        } else {
          item.append(element('span','No applied choice for this update.'));
          if(last) item.append(element('p','Previously applied: '+recordTitle(last)+'.'));
        }
        if(current && current.id!==applied) item.append(element('p','Selected for review: '+current.label+'. Apply to update the plan.'));
        list.append(element('dt',label),item);
      }
      section.append(list);
      const supplied = answers.filter(a=>a.value && (a.label || a.field_id));
      if(supplied.length) section.append(element('p','Your answers: '+supplied.map(a=>(a.label || natural(a.field_id))+' — '+pretty(a.value)).join('; ')));
      this.content.append(section);
    }
    renderSlot({slot,kind,label,tool,options,selected,applied,proposed}) {
      const section = element('section');
      Object.assign(section.dataset,{toolSlot:slot,toolKind:kind});
      section.append(element('h2',label));
      const workspace = this.session.workspace;
      const submitted = new Map((workspace.task_spec?.submitted_answers || []).map(answer=>[answer.field_id,answer.value]));
      const rules = (workspace.generated_presentation.evidence_workspace.answer_checks?.[slot] || [])
        .filter(rule=>typeof submitted.get(rule.field_id)==='string' && submitted.get(rule.field_id).includes(rule.quote));
      const conflicts = option => rules.filter(rule=>typeof option[rule.fact]==='boolean' && option[rule.fact]!==rule.expected);
      const appliedOption = options.find(option=>option.id===applied);
      if (appliedOption && selected && selected!==applied) {
        section.append(this.action('Discard pending change to '+label,async()=>{
          await Panels.select_evidence({tool_id:tool.id,result_id:applied});
          this.render(await Panels.state());
        }));
      }
      if (!options.length) {
        const browse = this.action('Browse '+label, async()=>{
          await Panels.search_evidence({kind:slot,query:{query:'',limit:5}});
          this.render(await Panels.state());
        });
        browse.dataset.evidenceDiscovery='true';
        section.append(browse);
      }
      if (options.length) {
        const disclosure=element('details');
        disclosure.append(element('summary','Find more '+label+' options'));
        const caption=element('label','Filter public records by a keyword from your requirements');
        const term=element('input');
        term.type='search'; term.placeholder='Keyword or name';
        caption.append(term); disclosure.append(caption);
        const lookup=this.action('Search more '+label+' options',async()=>{
          const query=term.value.trim();
          if(!query) return;
          const found=await Panels.search_evidence({kind:slot,query:{query,limit:5}});
          this.render(found.session || await Panels.state());
          this.notice.textContent=(found.tool?.results || []).length+' matching records. Your reviewed options and current selection are retained.';
        });
        lookup.dataset.evidenceDiscovery='true';
        lookup.disabled=true;
        term.addEventListener('input',()=>{lookup.disabled=!term.value.trim();});
        disclosure.append(lookup); section.append(disclosure);
      }
      const list = element('ul');
      list.className='option-comparison';
      for (const option of options) {
        const item=element('li');
        const detail=element('div');
        const title = option.label || option.title || option.id;
        const isSelected = option.id===selected;
        const mismatches = conflicts(option);
        const label = (isSelected?'Selected candidate result: ':'Select candidate result: ')+title +
          (mismatches.length?' — Possible conflict with your answer':'');
        const button = this.action(label,async()=>{
          if (isSelected) return;
          await Panels.select_evidence({tool_id:tool.id,result_id:option.id});
          this.render(await Panels.state());
          this.notice.textContent='Selected '+title+'.';
        });
        Object.assign(button.dataset,{toolId:tool.id,toolResultId:option.id});
        button.setAttribute('aria-pressed',String(isSelected));
        button.disabled=isSelected;
        item.append(button,detail);
        for (const rule of mismatches) {
          const warning = element('p');
          warning.append(element('strong',natural(rule.fact)+': '+(option[rule.fact]?'yes':'no')+'. '),
            element('span','You said: “'+rule.quote+'”'));
          detail.append(warning);
        }
        const status = [proposed?.id===option.id?'Recommended':'', option.id===applied?'Applied to current plan':''].filter(Boolean);
        detail.append(element('p',[...status,facts(option)].filter(Boolean).join(' · ')));
        list.append(item);
      }
      if (options.length) section.append(list);
      this.content.append(section);
    }
    renderDiscovery(config, tools) {
      const section = element('section');
      section.append(element('h2','Explore available evidence'));
      const label=element('label','Search records by keyword');
      const field=element('input');
      const previous = tools.find(t=>!t.selection_eligible && t.query?.phase===0 && !t.query.kind);
      field.type='search'; field.value=previous?.query?.query || config.discovery_query || ''; field.placeholder='Enter a name or keyword';
      label.append(field);section.append(label);
      const button=this.action('Search available evidence',async()=>{
        const query=field.value.trim();
        if (!query) { this.notice.textContent='Enter a keyword first.'; field.focus(); return; }
        const result=await Panels.search_evidence({kind:'',query:{query,limit:5}});
        this.render(result.session || await Panels.state());
        this.notice.textContent=(result.tool?.results || []).length ? 'Results for “'+query+'”.' : 'No matches for “'+query+'”.';
      });
      button.dataset.evidenceDiscovery='true';
      const updateSearch = () => { button.disabled=!field.value.trim() || field.value.trim()===previous?.query?.query; };
      field.addEventListener('input',updateSearch);
      updateSearch();
      section.append(button);
      for (const tool of tools.filter(t=>!t.selection_eligible && t.query?.phase===0)) {
        for (const row of tool.results || []) section.append(element('p',(row.label || row.id)+' — '+facts(row)));
      }
      this.content.append(section);
    }
    renderDecision(decision) {
      if (!decision?.required && !decision?.optional_fit) return;
      const section=element('section');
      const field=decision.information_request?.fields[0];
      const optional=decision.optional_fit;
      section.append(element('h2',optional ? 'Optional preference' : decision.question || 'Clarify your preferences'));
      for (const item of decision.options || []) {
        const choose=this.action(item.label,()=>Panels.resolve({option:item.id}));
        choose.dataset.option=item.id;
        section.append(choose);
      }
      if (field) {
        const records=this.session.workspace.generated_presentation.evidence_workspace.optional_question?.records || [];
        if (records.length) section.append(element('p',records.map(row=>row.label+' — '+row.value).join(' · ')));
        const label=element('label',field.prompt);
        const input=element('input');
        input.required=!optional;
        input.value=this.draft;
        input.dataset.userFact=field.id;
        label.append(input);
        const submit=this.action(optional?'Use my preference':'Submit required information and replan',()=>
          Panels.provide_information({answers:[{field_id:field.id,value:input.value.trim()}]}));
        const hint=element('p');
        hint.setAttribute('role','status');
        const sync=()=>{
          this.draft=input.value;
          submit.disabled=!input.value.trim();
          hint.textContent=submit.disabled?'':'Draft answer entered — click "'+submit.textContent+'" to submit your requirement and update the plan.';
          this.syncDraftWritebackGuard(!submit.disabled);
        };
        input.addEventListener('input',sync);
        sync();
        section.append(label,submit,hint);
      }
      const skip=optional?'Continue without answering':'Continue autonomously with assumptions';
      section.append(this.action(skip,()=>Panels.continue()));
      this.content.append(section);
    }
  }
  customElements.define('panels-evidence-workspace', EvidenceWorkspace);
})();
