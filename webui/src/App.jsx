import React, { useState } from 'react'
import { ConsoleLayout } from './components/ConsoleLayout'
import { LoginPage } from './pages/LoginPage'
import { InstanceList } from './features/instances/InstanceList'
import { InstanceStats } from './features/instances/InstanceStats'
import { Permissions } from './features/permissions/Permissions'
import { Templates, OperationProgress } from './features/templates/Templates'
import { useManager } from './hooks/useManager'

/** 按导航与会话状态组合控制台页面。 */
export function App() {
  const [page, setPage] = useState('overview')
  const [filter, setFilter] = useState('')
  const manager = useManager()
  function navigate(next) {
    setPage(next)
    manager.clearError()
  }
  function disconnect() {
    manager.disconnect()
    setFilter('')
    setPage('overview')
  }
  if (!manager.connected) {
    return <LoginPage busy={manager.busy} error={manager.error} onConnect={manager.connect}/>
  }
  return <ConsoleLayout page={page} busy={manager.busy}
    onNavigate={navigate} onDisconnect={disconnect}>
    {page === 'overview' && <InstanceStats instances={manager.instances} connected={manager.connected}/>}
    {manager.error && <p role="alert">{manager.error}</p>}
    <OperationProgress operation={manager.operation} log={manager.operationLog}/>
    {page === 'templates' && <Templates busy={manager.busy} call={manager.call} run={manager.run} onDeploy={manager.deploy}/>}
    {page === 'permissions' &&
      <Permissions busy={manager.busy} call={manager.call} run={manager.run}/>}
    {['overview', 'instances'].includes(page) &&
      <InstanceList instances={manager.instances} updated={manager.updated} busy={manager.busy}
        searchable={page === 'instances'} filter={filter} onFilter={setFilter}
        onRefresh={manager.refresh} onAction={manager.operate}/>}
  </ConsoleLayout>
}
