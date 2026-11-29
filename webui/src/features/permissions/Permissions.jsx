import React, { useState } from 'react'
import { GrantForm } from './GrantForm'

function PermissionRecords({ records, busy, onRevoke }) {
  if (!records.length) return <p>暂无数据库授权记录</p>
  return records.map(record => <div className="record" key={record.permission_type}>
    <div><strong>{record.permission_type}</strong>
      <small>{record.group_ids?.join('、') || '所有群聊'} · {record.expired_at ? new Date(record.expired_at).toLocaleString() : '长期有效'}</small>
    </div>
    <button disabled={busy} onClick={() => onRevoke(record.permission_type)}>撤销</button>
  </div>)
}

/** 授权和撤销均绑定到已查询的 QQ 身份，操作后重新读取权限。 */
export function Permissions({ call, run, busy }) {
  const [identity, setIdentity] = useState(null)
  const [query, setQuery] = useState('')
  async function lookup(id) {
    setIdentity(await call('permissions/list', { platform: 'qq', open_user_id: id }))
  }
  function save(fields) {
    run(async () => {
      const groups = fields.get('groups').trim()
      const ids = groups ? groups.split(/[,，\s]+/).map(Number) : null
      if (ids?.some(id => !Number.isSafeInteger(id) || id <= 0)) {
        throw new Error('请输入有效的内部群聊 ID')
      }
      const permission = fields.get('permission')
      if (!window.confirm('为 QQ ' + identity.open_user_id + ' 设置 ' + permission + ' 权限？已有同类型授权将被更新。')) return
      await call('permissions/grant', {
        platform: 'qq', open_user_id: identity.open_user_id, permission_type: permission,
        group_ids: ids, expired_at: fields.get('expiry') ? new Date(fields.get('expiry')).toISOString() : null,
      })
      await lookup(identity.open_user_id)
    })
  }
  function revoke(permission) {
    if (!window.confirm('撤销该用户的 ' + permission + ' 权限？')) return
    run(async () => {
      await call('permissions/revoke', { platform: 'qq', open_user_id: identity.open_user_id, permission_type: permission })
      await lookup(identity.open_user_id)
    })
  }
  function search(event) {
    event.preventDefault()
    run(() => lookup(query.trim()))
  }
  return <section className="panel">
    <h2>用户权限</h2>
    <form onSubmit={search}><fieldset disabled={busy}>
      <label>QQ 用户 ID<input required value={query} onChange={e => { setQuery(e.target.value); setIdentity(null) }}/></label>
      <button disabled={!query.trim()}>查询权限</button>
    </fieldset></form>
    {identity && <div key={identity.open_user_id}>
      <h3>QQ {identity.open_user_id}</h3><p>全局权限 · {identity.global_permission}</p>
      <PermissionRecords records={identity.permissions} busy={busy} onRevoke={revoke}/>
      <h3>设置授权</h3><GrantForm busy={busy} onSave={save}/>
    </div>}
  </section>
}
