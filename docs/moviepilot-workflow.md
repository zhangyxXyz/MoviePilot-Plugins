# MoviePilot 工作流

订阅负责把想看的作品放进媒体库，刷流负责在容量预算内选择任务。两条流程都可以利用已有文件辅种。下图展示启用相关联动后的典型流程，实线表示任务流向，虚线表示提供核验依据。各项自动操作需要分别配置。

```mermaid
flowchart TB
    subgraph library["订阅与归档"]
        A["自动订阅<br/>按来源创建订阅"] --> B["订阅助手（增强版）<br/>补搜、洗版、候选查重"]
        B --> C["下载保护<br/>核对哈希、选集与路径"]
        C --> D["下载器完成下载<br/>MoviePilot 整理入库"]
        D --> E["自动转移做种<br/>校验选集，等待成功上报"]
        E --> F["归档端持续做种"]
    end

    subgraph traffic["刷流与辅种"]
        G["站点刷流<br/>检查免费期、下载位和容量"] --> H["刷流主种完成下载"]
        H --> I["IYUU 自动辅种<br/>跨端查重，复用文件"]
        H --> J["站点刷流<br/>评估主种与关联辅种"]
        I -.->|辅种来源| J
    end

    K["H&amp;R 助手<br/>核对考核，按操作提供许可"]
    L["种子清理<br/>巡检重复、失效与旧版任务"]
    K -.->|交接许可| E
    K -.->|暂停或回收许可| J
    K -.->|按清理类型核验| L
    C -.->|核实新旧版本关系| L
    F -.->|归档状态| L
    I -.->|零下载证明| K

    style library fill:transparent,stroke:#98b1d5
    style traffic fill:transparent,stroke:#83b8ab
    classDef task fill:#ffffff,stroke:#8397ae,color:#283a50
    classDef decision fill:#fff1ce,stroke:#b78121,color:#523600
    classDef active fill:#daf4eb,stroke:#24846c,color:#114c3c
    classDef inspect fill:#e6edff,stroke:#5976b4,color:#203969
    class A,B,D,G task
    class C,K decision
    class F,H active
    class E,I,J,L inspect
```

## 遇到重复任务，先看哪一环

| 现象 | 负责核对的插件 |
| --- | --- |
| 同一作品再次出现在订阅候选中 | [自动订阅](../plugins.v3/autosubscribe/README.md) 核对作品、季数、已有订阅和媒体库。[订阅助手（增强版）](../plugins.v3/subscribeassistantenhanced/README.md) 可按完整哈希提前查重，源任务消失时也可核对归档端，避免误触发补搜。 |
| 不同种子会写到同一个文件 | [下载保护](../plugins.v3/downloadguard/README.md) 在标准下载流程提交前检查保存路径和临时目录。直接向下载器添加的任务不经过这一步。目录监控重新发现旧文件也会触发整理，单看失败记录无法判断是否重复下载。 |
| 两个下载器持有同站同哈希的任务 | [自动转移做种](../plugins.v3/torrenttransfer/README.md) 交接期间会短暂保留两端任务。先看目标端选集和本次启动后的上报结果。允许退源时只移除源任务，保留文件。 |
| 不同站点的种子共用一份文件 | [IYUU 自动辅种](../plugins.v3/iyuuautoseed/README.md) 可以复用完整数据，记录辅种来源。[站点刷流](../plugins.v3/brushflow/README.md) 仅在开启联动且来源和文件清单都相符时，才把主种和辅种放在一起评估。 |

## 哪些情况下保留文件

- **考核仍有疑问。** 联动 [H&R 助手](../plugins.v3/hitandrun/README.md) 时，调用方按下载器、哈希、添加时间和站点核对当前许可。允许暂停并不代表可以删文件。即使 IYUU 能证明辅种没有下载流量，仍需按站点策略确认本人是否有考核。免考也不能绕过手动保护或文件引用检查。
- **只退出副本。** [种子清理](../plugins.v3/torrentcleanup/README.md) 处理重复辅种交接或确认失效的任务时保留数据。洗版后回收旧版需另行授权，只有部分集数被替换时保留旧包。
- **仍有人使用这份数据。** 刷流整组回收前逐个检查成员的保留期、活动、下载需求和考核。退出任务后再次核对文件引用。存在组外引用、额外硬链接或路径不明时保留文件。容量超过清理线也不会跳过这些检查。
