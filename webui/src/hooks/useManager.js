import { useState } from 'react'
import { request } from '../api'

/** 维护内存会话和实例快照，统一处理管理操作的等待与错误状态。 */
export function useManager() {
  const [token, setToken] = useState('')
  const [instances, setInstances] = useState([])
  const [updated, setUpdated] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const call = (path, body) => request(token, path, body)
  async function run(operation) {
    setBusy(true)
    setError('')
    try {
      await operation()
    } catch (cause) {
      setError(cause.message)
    } finally {
      setBusy(false)
    }
  }
  async function synchronize(credential) {
    setInstances(await request(credential, 'instances/list', {}))
    setUpdated(new Date().toLocaleTimeString())
  }
  function connect(credential) {
    return run(async () => {
      await request(credential, 'health')
      await synchronize(credential)
      setToken(credential)
    })
  }
  function disconnect() {
    setToken('')
    setInstances([])
    setUpdated('')
    setError('')
  }
  function operate(id, action) {
    return run(async () => {
      const result = await call('instances/' + action, { instance_id: id })
      setInstances(current => current.map(row => row.instance_id === id ? result : row))
      await synchronize(token)
    })
  }
  return { connected: Boolean(token), instances, updated, busy, error, clearError: () => setError(''),
    connect, disconnect, refresh: () => run(() => synchronize(token)), operate, call, run }
}
