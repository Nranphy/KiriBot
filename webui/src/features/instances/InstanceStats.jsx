import React from 'react'

/** 从最近一次同步的实例列表计算运行概览。 */
export function InstanceStats({ instances, connected }) {
  const running = instances.filter(instance => instance.running).length
  const stats = [['实例总数', instances.length], ['运行中', running], ['已停止', instances.length - running]]
  return <section className="stats" aria-label="实例统计">
    {stats.map(([name, value], index) => <article key={name}>
      <span><i className={'dot d' + index}/>{name}</span><strong>{connected ? value : '—'}</strong>
    </article>)}
  </section>
}
