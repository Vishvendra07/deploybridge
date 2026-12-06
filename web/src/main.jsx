import React, { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { ArrowDownToLine, ArrowRight, Check, ChevronRight, CircleHelp, UserRound, X } from 'lucide-react';
import { request } from './api';
import './style.css';

const tabNames = ['Run preview', 'Mappings', 'Validation', 'Issues', 'Activity'];
const steps = [
  ['Discover', 'Inspect the source records and field types.'],
  ['Dry run', 'Review the proposed changes before applying.'],
  ['Approve', 'Record approval for this exact migration plan.'],
  ['Apply', 'Write the approved changes in repeat-safe batches.'],
  ['Reconcile', 'Verify the target matches the approved plan.'],
  ['Roll back', 'Restore records that are safe to revert.'],
];
const stateStep = { planned: 2, approved: 3, applying: 3, applied: 4, reconciled: 5, rolled_back: 6, superseded: 6 };
const actionByStep = ['Discover source', 'Prepare dry run', 'Approve migration', 'Apply migration', 'Reconcile run', 'Roll back'];
const label = { ready: 'Ready', review: 'Needs review', rejected: 'Rejected', create: 'Create', update: 'Update', unchanged: 'No changes' };

function Changes({ rows, onResolve, busy }) {
  return (
    <div className="table-wrap">
      <table>
        <thead><tr><th scope="col">Record</th><th scope="col">Changes</th><th scope="col">Resolution</th></tr></thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={row.source_id + '-' + index}>
              <td><strong>{row.document.name || 'Unnamed record'}</strong><span>{row.document.detail}</span><small>{row.source_id || 'Missing identifier'}</small></td>
              <td><strong>{row.action === 'ready' ? label[row.operation] : 'Held from apply'}</strong><span>{row.reason || row.document.stage}</span></td>
              <td>
                <span className={'pill ' + row.action}>{label[row.action]}</span>
                {onResolve && row.action === 'review' && row.candidates.map(candidate => (
                  <button className="candidate" type="button" key={candidate} disabled={busy}
                    onClick={() => onResolve(row.source_id, candidate)}>Use {candidate}</button>
                ))}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {!rows.length && <p className="empty">No records in this view.</p>}
    </div>
  );
}

function KeyValue({ data, name, value }) {
  return (
    <div className="table-wrap"><table>
      <thead><tr><th scope="col">{name}</th><th scope="col">{value}</th></tr></thead>
      <tbody>{Object.entries(data).map(([key, entry]) => (
        <tr key={key}><td>{key}</td><td>{Array.isArray(entry) ? entry.join(', ') : entry}</td></tr>
      ))}</tbody>
    </table></div>
  );
}

function Preview({ tab, deployment, discovery, run, onResolve, busy }) {
  const rows = run?.plan.changes || [];
  if (tab === 'Mappings') {
    return <><h2>Field mappings</h2><p className="caption">Configuration revision {deployment.version}</p><KeyValue data={deployment.fields} name="Target field" value="Source field" /><h3>Stage mapping</h3><KeyValue data={deployment.stages} name="Source stage" value="Target stage" /></>;
  }
  if (tab === 'Validation') {
    const schema = run?.plan.schema || discovery?.schema;
    return <><h2>Source validation</h2><p className="caption">Field types observed during source discovery.</p>{schema ? <KeyValue data={schema} name="Field" value="Observed types" /> : <p className="empty">Discover the source to inspect its schema.</p>}</>;
  }
  if (tab === 'Issues') {
    return <><h2>Issues</h2><p className="caption">Review held identity matches and rejected source rows.</p><Changes rows={rows.filter(row => row.action !== 'ready')} onResolve={run?.state === 'planned' ? onResolve : undefined} busy={busy} /></>;
  }
  if (tab === 'Activity') {
    return <><h2>Run activity</h2><p className="caption">Recorded state changes for this migration.</p>{run?.activity.length ? <KeyValue data={Object.fromEntries(run.activity.map(item => [new Date(item.at).toLocaleString() + ' · ' + item.code.replaceAll('_', ' '), item.code]))} name="Event" value="Code" /> : <p className="empty">Prepare a dry run to start recording activity.</p>}</>;
  }
  const count = name => rows.filter(row => row.action === name).length;
  return <>
    <h2>Migration preview</h2>
    <p className="caption">Inspect the records and proposed changes for this migration.</p>
    <dl className="summary">
      {[['Ready', count('ready')], ['In review', count('review')], ['Rejected', count('rejected')], ['Applied', run?.applied || 0]].map(([name, value]) => (
        <div key={name}><dt>{name}</dt><dd>{value}</dd></div>
      ))}
    </dl>
    {run ? <Changes rows={rows} /> : <p className="empty">Prepare a dry run to see the migration preview.</p>}
  </>;
}

function Workspace({ deployment }) {
  const [tab, setTab] = useState('Run preview');
  const [discovery, setDiscovery] = useState(null);
  const [run, setRun] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [hold, setHold] = useState(false);
  const root = '/deployments/' + deployment.tenant;
  const url = run ? root + '/runs/' + run.id : null;
  const current = run ? stateStep[run.state] : (discovery ? 1 : 0);
  const reviews = run?.plan.changes.filter(row => row.action === 'review').length || 0;

  useEffect(() => {
    const last = sessionStorage.getItem('deploybridge-run-' + deployment.tenant);
    if (!last) return;
    let active = true;
    request(root + '/runs/' + last).then(result => {
      if (active) setRun(result);
    }).catch(() => {
      if (active) sessionStorage.removeItem('deploybridge-run-' + deployment.tenant);
    });
    return () => { active = false; };
  }, [deployment.tenant, root]);

  useEffect(() => {
    if (run?.state !== 'applying') return;
    const timer = setInterval(() => request(url).then(setRun).catch(() => {}), 1800);
    return () => clearInterval(timer);
  }, [run?.state, url]);

  async function resolve(sourceId, targetId) {
    setBusy(true);
    setError('');
    setMessage('');
    try {
      const result = await request(url + '/resolve', 'POST', {source_id:sourceId, target_id:targetId});
      setRun(result);
      sessionStorage.setItem('deploybridge-run-' + deployment.tenant, result.id);
      setTab('Run preview');
      setMessage('Identity resolved in a new dry run. Review it before approving.');
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  async function task(name) {
    setBusy(true);
    setMessage('');
    setError('');
    try {
      if (name === 'Discover source') {
        setDiscovery(await request(root + '/discover'));
        setTab('Validation');
      } else if (name === 'Prepare dry run') {
        const result = await request(root + '/runs', 'POST');
        setRun(result);
        sessionStorage.setItem('deploybridge-run-' + deployment.tenant, result.id);
        setTab('Run preview');
      } else if (name === 'Approve migration') {
        setRun(await request(url + '/approve', 'POST', {operator:'local-operator', skip_review:hold}));
      } else if (name === 'Apply migration') {
        const result = await request(url + '/apply', 'POST');
        setRun(result.run);
        if (result.run.state === 'applied') setMessage('Migration applied.');
      } else if (name === 'Reconcile run') {
        const result = await request(url + '/reconcile', 'POST');
        setRun(await request(url));
        if (result.verified) setMessage(result.matched + ' target records verified.');
        else setError(result.drift.length + ' target records differ from the approved plan.');
      } else if (name === 'Roll back') {
        if (!window.confirm('Roll back this migration? Records edited since apply will be preserved.')) return;
        const result = await request(url + '/rollback', 'POST');
        setRun(await request(url));
        setMessage(result.restored + ' restored · ' + result.conflicts.length + ' conflicts preserved.');
      } else if (name === 'Create Gitea follow-up issues') {
        const result = await request('/connectors/gitea/handoff/' + run.id, 'POST');
        setRun(await request(url));
        setMessage(result.new_issues + ' new local follow-up issues.');
      }
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  return <div className="workspace">
    <header className="heading">
      <div><h1>{deployment.title}</h1><p>{deployment.description}</p></div>
      <button className="primary" disabled={busy || current === 3} onClick={() => task('Prepare dry run')}>Prepare dry run <ArrowRight size={18} /></button>
    </header>
    <nav aria-label="Run views" className="tabs">
      {tabNames.map(name => <button key={name} aria-current={name === tab ? 'page' : undefined} onClick={() => setTab(name)}>{name}</button>)}
    </nav>
    {(message || error) && <p className={'notice ' + (error ? 'error' : '')} role={error ? 'alert' : 'status'}>{error || message}</p>}
    <div className="panels">
      <section className="panel"><Preview tab={tab} deployment={deployment} discovery={discovery} run={run} onResolve={resolve} busy={busy} /></section>
      <aside className="panel controls">
        <h2>Run controls</h2>
        <p className="caption">Guide and execute the migration run.</p>
        <ol className="steps">
          {steps.map(([name, description], index) => <li key={name} aria-current={current === index ? 'step' : undefined}>
            <span className={'marker ' + (current > index ? 'done' : '')} aria-hidden="true">{current > index && <Check size={17} />}</span>
            <div><strong>{name}</strong><span>{description}</span></div>
          </li>)}
        </ol>
        {current === 2 && reviews > 0 && <label className="hold"><input type="checkbox" checked={hold} onChange={event => setHold(event.target.checked)} /> Keep {reviews} unresolved {reviews === 1 ? 'record' : 'records'} on hold</label>}
        {current < steps.length && <button className={current === 5 ? 'secondary' : 'primary'} disabled={busy || (current === 2 && reviews > 0 && !hold) || run?.state === 'applying'} onClick={() => task(actionByStep[current])}>{run?.state === 'applying' ? 'Migration is running' : busy ? 'Working…' : actionByStep[current]}</button>}
        {run?.state === 'reconciled' && deployment.tenant === 'sales' && <div className="handoff">
          <a href="/api/connectors/gitea/connect">Connect local Gitea <ChevronRight size={15} /></a>
          <button className="secondary" disabled={busy || !run.outputs.pending} onClick={() => task('Create Gitea follow-up issues')}>Create Gitea follow-up issues</button>
        </div>}
        {run && <a className="support" href={url + '/support'}><ArrowDownToLine size={16} /> Download support bundle</a>}
      </aside>
    </div>
  </div>;
}

function App() {
  const [deployments, setDeployments] = useState([]);
  const [selected, setSelected] = useState('sales');
  const [error, setError] = useState('');
  const [modal, setModal] = useState(null);
  useEffect(() => { request('/deployments').then(setDeployments).catch(problem => setError(problem.message)); }, []);
  const deployment = deployments.find(item => item.tenant === selected);
  return <div className="shell">
    <aside className="sidebar">
      <a href="/" className="brand">DeployBridge</a>
      <nav aria-label="Deployments">
        {deployments.map(item => <button key={item.tenant} aria-current={item.tenant === selected ? 'page' : undefined} onClick={() => setSelected(item.tenant)}>{item.title}</button>)}
      </nav>
    </aside>
    <main>
      <div className="topbar">
        <strong>Migration workbench</strong><span>Local sandbox</span>
        <div><button className="plain" onClick={() => setModal('help')}><CircleHelp size={17} /> Help</button><button className="plain" onClick={() => setModal('operator')}><UserRound size={17} /> Operator</button></div>
      </div>
      {error ? <p role="alert" className="notice error">{error}</p> : deployment ? <Workspace key={selected} deployment={deployment} /> : <p role="status" className="empty">Loading deployments…</p>}
    </main>
    {modal && <dialog ref={item => item && !item.open && item.showModal()} onClose={() => setModal(null)}>
      <button aria-label="Close" className="plain close" onClick={() => setModal(null)}><X size={20} /></button>
      {modal === 'help' ? <><h2>Migration workbench</h2><p>Select a deployment, prepare a dry run, and review all held rows before applying. The local sandbox uses synthetic records.</p></> :
        <form onSubmit={event => { event.preventDefault(); sessionStorage.setItem('deploybridge-token', new FormData(event.currentTarget).get('token')); setModal(null); }}>
          <h2>Operator credential</h2><label>Token <input name="token" type="password" required autoComplete="off" /></label><button className="primary">Save for this tab</button>
        </form>}
    </dialog>}
  </div>;
}

createRoot(document.getElementById('root')).render(<App />);
