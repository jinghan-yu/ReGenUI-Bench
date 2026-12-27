(() => {
  const allowed = new Set(('main header footer section article nav aside div span h1 h2 h3 h4 h5 h6 p ol ul li ' +
    'table thead tbody tfoot th td tr caption dl dt dd em strong b i br hr time small blockquote code ' +
    'pre figure figcaption mark sup sub panels-evidence-workspace').split(' '));
  const attributes = new Set(['style','class','colspan','rowspan','scope','lang','dir']);
  const safeStyle = text => !/url\s*\(|@import|expression\s*\(/i.test(text);
  const root = document.querySelector('main');
  const confirm = document.querySelector('footer button');
  const visible = node => node.getClientRects().length > 0 && node.checkVisibility({
    checkOpacity:true, checkVisibilityCSS:true
  });
  function copy(source, target) {
    for (const child of source.childNodes) {
      if (child.nodeType === Node.TEXT_NODE) {
        target.append(document.createTextNode(child.data));
        continue;
      }
      const tag = child.localName;
      if (!allowed.has(tag)) continue;
      const node = document.createElement(tag);
      if (tag !== 'panels-evidence-workspace') {
        for (const attr of child.attributes) {
          if (attributes.has(attr.name) && (attr.name !== 'style' || safeStyle(attr.value))) {
            node.setAttribute(attr.name, attr.value);
          }
        }
        copy(child,node);
      }
      target.append(node);
    }
  }
  window.showWorkspace = async ({html, revision}) => {
    const methods = ['state','search_evidence','inspect_evidence','select_evidence',
      'writeback','provide_information','continue','resolve'];
    window.Panels = Object.fromEntries(methods.map(name => [name, body =>
      window.dispatchAction(revision,name,body || {})]));
    const doc = new DOMParser().parseFromString(html,'text/html');
    const fragment = document.createDocumentFragment();
    for (const style of doc.querySelectorAll('style')) {
      if (!safeStyle(style.textContent)) continue;
      const sheet = document.createElement('style');
      sheet.textContent = '@scope (#page) {' + style.textContent + '}';
      fragment.append(sheet);
    }
    copy(doc.body,fragment);
    root.replaceChildren(fragment);
    const widgets = root.querySelectorAll('panels-evidence-workspace');
    if (widgets.length !== 1) throw Error('A single workspace is required');
    await widgets[0].loaded;
    if (!visible(widgets[0]) || !widgets[0].session) throw Error('Workspace unavailable');
    window.confirmed = false;
  };
  confirm.addEventListener('click', () => { window.confirmed = true; });
  let sequence = 0;
  window.snapshot = ({ready,label}) => {
    confirm.textContent = label;
    confirm.disabled = !ready || Boolean(root.querySelector('input[data-user-fact]')?.value);
    const controls = Array.from(document.querySelectorAll('button,input,summary')).map((node,index) => {
      const input = node.localName === 'input';
      const name = input ? node.closest('label')?.innerText || node.placeholder : node.innerText;
      const group=node.closest('[data-tool-slot]');
      const slot=group?.dataset.toolSlot;
      const result=node.dataset.toolResultId;
      const field=node.dataset.userFact;
      if (!node.dataset.target) node.dataset.target='target-'+(++sequence);
      return {
        index, name, label:name, role:input?'textbox':'button', target_id:node.dataset.target,
        value:input ? node.value : undefined, required:input ? node.required : undefined,
        generated_ui:root.contains(node), visible:visible(node), enabled:!node.disabled,
        evidence_discovery:node.dataset.evidenceDiscovery==='true' || undefined,
        question_target:field, decision_field_id:field, field_role:field?'question_answer':undefined,
        decision_option:node.dataset.option, tool_id:node.dataset.toolId || slot,
        tool_slot:slot, tool_kind:group?.dataset.toolKind,
        tool_label:group?.querySelector('h2')?.textContent,
        tool_result_id:result, aria_pressed:result ? node.getAttribute('aria-pressed')==='true':undefined,
        writeback_slots:node.dataset.writebackSlots ? JSON.parse(node.dataset.writebackSlots):undefined
      };
    }).filter(c => c.visible);
    const current = root.querySelector('panels-evidence-workspace [aria-label="Current applied plan"]');
    return {controls, lines:root.innerText.split('\n').filter(Boolean),
      current_lines:current?.innerText.split('\n').filter(Boolean) || []};
  };
})();
