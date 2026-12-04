# 官方模板列表与 Instance 创建

状态：已确认

## 文档定位

本文记录官方模板列表和本地 Instance 创建的已确认需求。模板和 Instance 的概念见[项目背景](../architecture/project-overview.md)。

## 已确认要求

- KiriBot 维护官方 Template 列表，提供可供部署的机器人代码来源。
- 用户可以在 WebUI 选择模板并“从模板创建 Instance”。
- 创建结果是 Manager 本地目录中的独立应用，拥有自己的代码、环境变量、启动配置和工作目录。
- 同一模板可以创建多个 Instance，用户可以独立修改各自的代码。
- 用户也可以自行准备本地 Instance 目录并登记到 Manager，维护其启动命令和环境变量。
- Instance 自行实现插件业务，Manager 提供管理与通用能力。
- Instance 根据自身能力和配置接入 Gateway，连接规则见 [Instance 多 Gateway 连接支持](0002-Instance多Gateway连接支持.md)。

## 当前基础

仓库已有 NoneBot2 模板。用户目前需要手动复制模板或准备代码到 `instances/<ID>/`，安装依赖并在 JSON 中登记启动配置。官方模板列表和 WebUI 创建流程尚待实现。

## 验收条件

- WebUI 可展示官方模板列表，并从选定模板创建本地 Instance。
- 同一模板创建的多个 Instance 拥有独立目录和配置，可分别修改和运行。
- 用户自行准备的本地目录可登记为 Instance，并由 Manager 启停。
- 创建或登记结果保存到 Instance JSON 配置，重启 KiriBot 后仍可管理。
- 用户可以维护 Instance 的启动命令和自定义环境变量。

## 待确定事项

- 模板列表的维护位置、分发与更新方式，以及模板版本的选择方式。
- 创建过程中是否自动安装依赖，以及安装失败的处理方式。
- 创建完成后是否立即启动。
- 已创建 Instance 的模板更新方式及本地代码修改的处理。
