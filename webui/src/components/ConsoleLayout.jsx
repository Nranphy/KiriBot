import React from 'react'
import { Brand } from './Brand'
import { Button } from './Button'

const pages = {
  overview: ['运行概览', '▦'],
  instances: ['实例管理', '▤'],
  templates: ['模板部署', '▤'],
  permissions: ['权限管理', '⚿'],
}

/** 在不同屏宽下保持左侧导航，业务内容由当前页面提供。 */
export function ConsoleLayout({ page, busy, onNavigate, onDisconnect, children }) {
  return <div className="workspace">
    <aside>
      <Brand/>
      <nav aria-label="管理导航">
        {Object.entries(pages).map(([id, [name, icon]]) =>
          <button key={id} disabled={busy} aria-current={page === id ? 'page' : undefined}
            onClick={() => onNavigate(id)}><span aria-hidden="true">{icon}</span>{name}</button>)}
      </nav>
      <div className="session"><small>● 已连接</small><Button disabled={busy} onClick={onDisconnect}>断开连接</Button></div>
    </aside>
    <main className="content">
      <h1>{pages[page][0]}</h1>
      {children}
    </main>
  </div>
}
