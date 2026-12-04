import React, { useState } from 'react'
import { Button } from '../../components/Button'

/** 查看模板配置并提交后台部署任务。 */
export function Templates({ busy, call, run, onDeploy }) {
  const [templates, setTemplates] = useState({})
  const [loaded, setLoaded] = useState(false)
  const [selected, setSelected] = useState('')
  const [instanceId, setInstanceId] = useState('')
  const [name, setName] = useState('')
  const [connection, setConnection] = useState('napcat')
  const [env, setEnv] = useState('{}')
  const [timeout, setTimeoutValue] = useState(600)
  const [start, setStart] = useState(false)
  const [autoStart, setAutoStart] = useState(false)
  const template = templates[selected]

  function load() {
    return run(async () => {
      const result = await call('templates/list', {})
      setTemplates(result)
      setLoaded(true)
      setSelected('')
    })
  }
  function select(id) {
    setSelected(id)
    setTimeoutValue(templates[id]?.prepare?.timeout_seconds ?? 600)
  }
  function fillEnvironment() {
    setEnv(JSON.stringify({
      GATEWAY_URL: `{{{connection:onebot_v11,${connection},url}}}`,
      GATEWAY_TOKEN: `{{{connection:onebot_v11,${connection},token}}}`,
      PORT: '{{{instance:port}}}',
      MANAGER_URL: '{{{instance:manager_url}}}',
      MANAGER_TOKEN: '{{{instance:manager_token}}}',
    }, null, 2))
  }
  function submit(event) {
    event.preventDefault()
    let environment
    try {
      environment = JSON.parse(env)
      if (!environment || Array.isArray(environment) || typeof environment !== 'object' ||
        Object.values(environment).some(value => typeof value !== 'string')) {
        throw new Error('环境变量必须为字符串到字符串的 JSON 对象')
      }
    } catch (error) {
      run(async () => { throw new Error('环境变量格式错误：' + error.message) })
      return
    }
    onDeploy({ template_id: selected, instance_id: instanceId, name, connection,
      env: environment, prepare_timeout_seconds: Number(timeout), start, auto_start: autoStart })
  }
  return <section className="panel template-panel">
    <div className="section-head"><h2>从模板创建 Instance</h2>
      <Button disabled={busy} onClick={load}>{loaded ? '刷新模板' : '加载模板'}</Button></div>
    {!loaded && <p>加载 config/template.json 中的模板列表。</p>}
    {loaded && !Object.keys(templates).length && <p>暂无模板，请配置 config/template.json。</p>}
    {Object.keys(templates).length > 0 && <form onSubmit={submit}>
      <label>模板<select aria-label="模板" required value={selected} disabled={busy} onChange={e => select(e.target.value)}>
        <option value="">选择模板</option>
        {Object.entries(templates).map(([id, item]) => <option key={id} value={id} disabled={item.source.type === 'git'}>
          {item.name} · {item.source.type}{item.source.type === 'git' ? '（暂不支持）' : ''}
        </option>)}
      </select></label>
      {template && <>
        <p>{template.description}</p>
        <small>来源 {template.source.template_name || template.source.path}</small>
        <label>Instance ID<input required pattern="[A-Za-z0-9_-]+" value={instanceId} onChange={e => setInstanceId(e.target.value)}/></label>
        <label>名称<input required value={name} onChange={e => setName(e.target.value)}/></label>
        <label>Gateway 连接名<input required value={connection} onChange={e => setConnection(e.target.value)}/></label>
        <label>准备超时（秒）<input required type="number" min="1" step="1" value={timeout} onChange={e => setTimeoutValue(e.target.value)}/></label>
        <label>环境变量（JSON）<textarea rows="9" value={env} onChange={e => setEnv(e.target.value)} spellCheck={false}/></label>
        {template.source.type === 'preset' && template.source.template_name === 'nonebot2' &&
          <Button onClick={fillEnvironment}>填入 NoneBot2 连接环境变量</Button>}
        <label className="check-option"><input type="checkbox" checked={start} onChange={e => setStart(e.target.checked)}/>部署后启动</label>
        <label className="check-option"><input type="checkbox" checked={autoStart} onChange={e => setAutoStart(e.target.checked)}/>随 Manager 自动启动</label>
        <Button primary type="submit" disabled={busy}>部署 Instance</Button>
      </>}
    </form>}
  </section>
}

/** 在部署与重新准备期间展示阶段、结果和日志。 */
export function OperationProgress({ operation, log }) {
  if (!operation) return null
  const states = { pending: '等待执行', running: '处理中', succeeded: '成功', failed: '失败', cancelled: '已取消' }
  return <section className="panel operation-panel" aria-live="polite">
    <h2>{operation.instance_id} · {states[operation.state]}</h2>
    <p>{operation.stage}</p>
    {operation.error && <p role="alert">{operation.error}</p>}
    <small>日志 {operation.log_path}</small>
    <pre>{log || '等待输出…'}</pre>
  </section>
}
