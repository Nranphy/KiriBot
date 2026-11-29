import React from 'react'

/** 收集授权范围和有效期，通过父组件的操作流程提交。 */
export function GrantForm({ busy, onSave }) {
  function submit(event) {
    event.preventDefault()
    onSave(new FormData(event.currentTarget))
  }
  return <form onSubmit={submit}>
    <fieldset disabled={busy}>
      <label>权限类型<select name="permission">
        {['USER', 'ADMIN', 'SUPERADMIN', 'BANNED'].map(type => <option key={type}>{type}</option>)}
      </select></label>
      <label>内部群聊 ID<input name="groups" placeholder="逗号分隔，留空表示所有群聊"/></label>
      <label>到期时间<input type="datetime-local" name="expiry"/></label>
      <button>保存授权</button>
    </fieldset>
  </form>
}
