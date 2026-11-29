import React from 'react'

/** 统一操作按钮的视觉层级，默认避免意外提交表单。 */
export function Button({ primary = false, type = 'button', ...props }) {
  return <button type={type} className={primary ? 'primary' : 'utility'} {...props}/>
}
