const archive = JSON.parse(document.getElementById('experiment').textContent);
const field = id => document.getElementById(id);
const experiment = field('phase');
const method = field('new');
const control = field('base');
const number = x => x == null ? '—' : Number(x).toFixed(3);
const signed = x => (x > 0 ? '+' : '') + number(x);

function options(select, values, target) {
  select.replaceChildren(...values.map(([key, label]) => new Option(label, key)));
  select.value = values.some(([k]) => k === target) ? target : values[0][0];
}

function renderTable(id, headers, records) {
  const table = field(id);
  table.replaceChildren();
  const head = table.createTHead().insertRow();
  for (const name of headers) {
    const th = document.createElement('th');
    th.textContent = name;
    th.scope = 'col';
    head.appendChild(th);
  }
  const body = table.createTBody();
  for (const cells of records) {
    const row = body.insertRow();
    for (const cell of cells) row.insertCell().textContent = cell;
  }
}

function refresh() {
  const data = archive[experiment.value];
  const scores = new Map(data.rows.map(row => [row.name + '/' + row.problem, row]));
  const records = data.comparisons.filter(r => r.new === method.value && r.base === control.value);
  const total = records.find(r => r.problem === 'ALL');
  field('message').textContent = '平均差 ' + signed(total.diff) + ' ポイント。負なら ' + method.value +
    ' が良好。全 ' + total.n + ' 対応組、95%区間は対象問題を固定したseedの変動を表します。';
  const rows = records.map(r => {
    const x = scores.get(r.new + '/' + r.problem);
    const y = scores.get(r.base + '/' + r.problem);
    return [r.problem === 'ALL' ? '全体' : r.problem, number(x.gap), number(y.gap), signed(r.diff),
      '[' + signed(r.low) + ', ' + signed(r.high) + ']', [r.wins,r.ties,r.losses].join('／'),
      number(x.H),number(y.H),number(x.seconds),number(y.seconds)];
  });
  renderTable('result', ['問題',method.value+' (%)',control.value+' (%)','差 (pt)','95%区間','勝／分／敗',
    '方式 H','対照 H','方式 秒','対照 秒'],rows);
  const a = data.configs[method.value], b = data.configs[control.value];
  const fields = Object.keys(a).sort((x,y) => Number(a[y] !== b[y]) - Number(a[x] !== b[x]));
  renderTable('config',['設定項目',method.value,control.value],fields.map(k => [k,a[k],b[k]]));
}

function setControl() {
  const choices = archive[experiment.value].comparisons.filter(r => r.problem === 'ALL' && r.new === method.value);
  options(control,choices.map(r => [r.base,r.base]),method.value === 'FULL' ? 'FULL-noH' : 'H');
  refresh();
}

function setMethod() {
  const names = new Set(archive[experiment.value].comparisons.map(r => r.new));
  options(method,Array.from(names).sort().map(k => [k,k]),experiment.value === 'screen' ? 'H160' : 'FULL');
  setControl();
}

options(experiment,Object.entries(archive).map(([k,v]) => [k,v.label]),'confirm');
experiment.addEventListener('change',setMethod);
method.addEventListener('change',setControl);
control.addEventListener('change',refresh);
setMethod();
