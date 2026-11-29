import React from 'react'
import { Brand } from '../components/Brand'
import { Button } from '../components/Button'

/** 控制台唯一的凭据入口，登录失败时在表单内反馈。 */
export function LoginPage({ busy, error, onConnect }) {
  function submit(event) {
    event.preventDefault()
    onConnect(new FormData(event.currentTarget).get('token').trim())
  }
  return <main className="entry">
    <header><Brand/></header>
    <section className="login-card">
      <div className="cover" aria-hidden="true">
        <div className="bot"><span className="antenna"/><div className="face"><i/><i/></div></div>
        <span className="spark first">✦</span><span className="spark second">✧</span>
      </div>
      <div className="login-body">
        <h1>登录管理控制台</h1>
        <p>使用 Manager 的管理员 Token 连接 KiriBot。</p>
        <form onSubmit={submit}><fieldset disabled={busy}>
          <label>管理员 Token<input type="password" name="token" required pattern=".*\S.*" placeholder="输入管理员 Token" autoComplete="off"/></label>
          {error && <p role="alert">{error}</p>}
          <Button type="submit" primary>{busy ? '连接中…' : '进入控制台'} <span aria-hidden="true">→</span></Button>
        </fieldset></form>
      </div>
    </section>
  </main>
}
