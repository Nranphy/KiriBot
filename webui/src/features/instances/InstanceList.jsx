import React from 'react'

const actions = { start: '启动', stop: '停止', restart: '重启', prepare: '重新准备' }

function InstanceRow({ item, busy, onAction }) {
  function perform(action) {
    if (action === 'start' || window.confirm('确认' + actions[action] + '实例「' + item.name + '」？')) {
      onAction(item.instance_id, action)
    }
  }
  return <div className="record">
    <div><strong>{item.name}</strong><small>{item.instance_id} · {item.connection}{item.pid && ' · PID ' + item.pid}</small></div>
    <span className="status"><i className={item.running ? 'on' : ''}/>{item.preparing ? '准备中' : item.running ? '运行中' : '已停止'}</span>
    <div className="actions">
      {(item.running ? ['restart', 'stop'] : ['start', 'prepare']).map(action =>
        <button key={action} disabled={busy || item.preparing} onClick={() => perform(action)}>{actions[action]}</button>)}
    </div>
  </div>
}

/** 概览和实例管理共用列表，仅在管理页启用筛选。 */
export function InstanceList({ instances, updated, busy, searchable, filter, onFilter, onRefresh, onAction }) {
  const visible = instances.filter(item => !searchable || item.name.includes(filter) || item.instance_id.includes(filter))
  return <section className="panel">
    <div className="section-head">
      <div><h2>实例列表</h2><small>最近同步 {updated}</small></div>
      <button disabled={busy} onClick={onRefresh}>{busy ? '处理中…' : '刷新'}</button>
    </div>
    {searchable && <input aria-label="筛选实例" placeholder="搜索实例名称或 ID" value={filter} onChange={e => onFilter(e.target.value)}/>}
    {!instances.length && <p>尚未登记 Instance，可从模板部署，或在 config/instances.json 中配置。</p>}
    {instances.length > 0 && !visible.length && <p>没有匹配的实例</p>}
    {visible.map(item => <InstanceRow key={item.instance_id} item={item} busy={busy} onAction={onAction}/>)}
  </section>
}
