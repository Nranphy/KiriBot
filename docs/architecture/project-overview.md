# KiriBot 项目背景

## 文档定位

本文用于同步 KiriBot 的项目定位、核心概念和用户视角的整体架构。

## 项目背景

KiriBot 是面向单一管理员的机器人服务，支持多聊天平台、多协议接入和多种机器人框架。一套 KiriBot 统一管理多个协议端、机器人账号和本地 Instance，维护一份管理数据。协议连接、机器人账号和 Instance 分别描述接入通道、平台身份和业务运行单元。

主应用 Manager 提供管理功能、网关服务和通用工具，为具体的机器人应用提供运行基础。具体插件功能和业务配置由 Instance 自行维护，开发者可以选择框架并独立修改代码。

管理员可从命令行启动 KiriBot 并手动维护 JSON 配置，也可通过 WebUI 操作管理功能。模板列表与从模板部署 Instance 已提供管理入口，详见[模板部署与准备](templates.md)。完整 WebUI 初始化与模板功能的需求见 [WebUI 初始化与配置管理](../requirements/0001-WebUI初始化与配置管理.md)和[官方模板列表与Instance创建](../requirements/0003-官方模板列表与Instance创建.md)。

## 核心概念

| 组件 | 职责 |
| --- | --- |
| KiriBot | 一套完整的机器人服务，包含 Manager、WebUI、配置和统一的管理数据库。 |
| Manager | KiriBot 的主应用，负责管理 Instance，并为其提供平台接入和通用工具。 |
| Controller | Manager 的管理入口，通过 Bot 指令和 HTTP API 两种方式向管理员提供管理功能。 |
| Gateway | Manager 的协议网关。外部协议端与 Instance 都连接到 Gateway，由它在两端之间转发平台事件、API 请求和响应。 |
| Template | 可供部署的机器人实现模版，以代码仓库作为来源。框架名描述其采用的技术，同一种框架可以对应多个模版仓库。 |
| Instance | 由 Manager 管理的本地机器人应用。代码可来自模版或用户自行准备的目录，各 Instance 独立维护代码、环境变量和工作目录，由 Manager 独立启停。 |

## 项目架构

```mermaid
flowchart LR
    User["普通用户"]
    Admin["管理员"]
    Platforms["聊天平台"]
    External["多个外部协议端与账号"]
    Instance["多个本地 Instance"]

    subgraph Manager["Manager 主应用"]
        Gateway["Gateway"]
        Controller["Controller"]
        Services["管理服务"]
        Tools["通用工具"]
        Gateway <-->|Bot 管理指令与回复| Controller
        Controller --> Services
    end

    User <-->|消息与机器人回复| Platforms
    Admin -->|Bot 指令| Platforms
    Admin --> WebUI["WebUI"]
    WebUI -->|HTTP API| Controller
    Admin -->|HTTP API| Controller
    Services --> Database[("统一管理数据库")]
    Platforms <--> External
    External <-->|平台协议| Gateway
    Gateway <-->|平台事件与 API 调用| Instance
    Services -->|管理进程| Instance
    Instance -->|调用| Tools
```

## 目录结构

当前代码目录与模块职责见[总体架构](overview.md#目录结构)，文档分类与阅读入口见[文档导航](../README.md)。
