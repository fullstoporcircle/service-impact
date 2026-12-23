# ServiceImpact 2.2 — Sprint 2 设计审计

**状态：**研究与设计决策，尚未实现 OTel Connector 或核心模型变更  
**分支基线：**`incident-replay-evidence` @ `1a618db9b94583f17f4678d27cf7043c44203e91`  
**核查日期：**2026-12-23

## 1. 决策摘要

建议把 OpenTelemetry Span 作为独立的运行时证据模型导入，另行派生“观察到的运行时交互”。不要把 Span 塞进现有 Event，也不要把 OTel 观察到的交互直接写成静态 `DEPENDS_ON`。静态目录关系、运行时调用证据和因果判断应分别保存、展示和验证。

推荐最小产品方向是“声明依赖与观测交互的可审计对照”：对齐服务身份后比较静态目录边与指定窗口内观察到的交互，并标出映射来源、证据完整性及未知项。基于现有公开 Jaeger、Grafana Tempo、Backstage 能力，单纯显示 Trace 或服务拓扑不足以形成差异。Sprint 3 可先做离线合成样例和映射审核 PoC，再据 20 类语义测试决定是否继续。

**本轮没有改代码、Schema、benchmark 或主分支。**

## 2. 官方语义基线

截至核查日，OpenTelemetry 文档导航显示规范版本 1.64.0，OTLP 稳定信号版本为 1.12.0，Semantic Conventions 为 1.46.0。Trace Data Model 页面仍标为 Release Candidate，设计需保留对规范演进的余地。实现时应锁定并记录实际消费的 OTLP proto / 语义约定版本，而不是依赖 `latest` 文档链接。

- Trace 是从收到的 Spans 按 TraceId 与关系组装出的视图，不是采集端导出的单一 Trace 对象。Span 是一次操作观察，包含上下文、父关系、时间、属性、事件、链接、状态、Resource 和 instrumentation scope。[Trace Data Model](https://opentelemetry.io/docs/specs/otel/trace/data-model/)
- Span 唯一键是 `(TraceId, SpanId)`。TraceId 是 16 字节且不能全零，SpanId 是 8 字节且不能全零。父 Span 归属于同一 TraceId，根 Span 的 ParentSpanId 为空。Links 是独立的关联，可跨 Trace，不能因此合并 TraceId。
- 接收可乱序，Span 的时间戳不能证明跨进程全局因果顺序。父子关系表达因果结构，Start/End 时间适合展示持续区间和重叠。Trace 的根可能因采集缺失而未被收到；即使所有已收到 ParentSpanId 都可解析，也不能据此证明 Trace 完整。
- `SpanKind` 描述操作角色。CLIENT 通常是请求侧，SERVER 通常是接收侧，但“通常”不是保证。PRODUCER/CONSUMER 支持异步工作流，不能硬解释成同步 RPC。INTERNAL 是进程内部操作。[Tracing API](https://opentelemetry.io/docs/specs/otel/trace/api/)
- Status 是操作状态（Unset、Ok、Error），不是根因。HTTP 5xx 通常会标记 Error，但它只说明该 HTTP 操作的错误状态；不能推出哪个服务是事故根因。[HTTP Span conventions](https://opentelemetry.io/docs/specs/semconv/http/http-spans/)
- Resource 描述产生遥测的实体。`service.name` 是逻辑服务名；同一服务的多个水平实例一般共享它。`service.instance.id` 用于区分服务实例，不能当作另一个逻辑服务。`service.namespace` 参与逻辑服务标识；版本、环境、集群和 Pod 等是上下文或部署范围，不能未经规则直接折叠进服务身份。[Service resource conventions](https://opentelemetry.io/docs/specs/semconv/resource/service/)
- Sampling、过滤、导出丢失、延迟到达和查询窗口均可能造成片段。Sampled 标志不等于当前查询已完整，也不提供导出成功证明。[Trace SDK](https://opentelemetry.io/docs/specs/otel/trace/sdk/)

### 必须分开的四种判断

| 维度 | 回答的问题 | 允许的结论 |
|---|---|---|
| 结构有效性 | ID、时间和字段是否符合接受的 OTel 数据约束？ | VALID / INVALID |
| 片段完整性 | 给定数据源、查询与时间窗，是否有足够依据说已收齐？ | COMPLETE / PARTIAL / UNKNOWN |
| 实体解析 | Resource 是否通过明确映射关联到目录服务或实例？ | RESOLVED / AMBIGUOUS / UNRESOLVED |
| 根因判断 | 是否有独立、可审计的因果证据支持某个根因？ | 另行评估，不从 Span Status 推导 |

完整性没有“无缺父引用即完整”这一规则。COMPLETE 只能在有可追溯的来源闭合信号或可信采集边界时给出。否则即便结构有效，完整性仍是 UNKNOWN。已知缺父、Dropped counts 或已知采样/过滤缺口可标为 PARTIAL。身份冲突、非法 ID、同键冲突数据或父循环应标为 INVALID/CONFLICT，并阻断被冲突关系支持的候选边。

## 3. 现有仓库审计

检查对象为基线 SHA 中 `src/service_impact/investigation.py`、`src/service_impact/graph_model.py`、`src/service_impact/evidence.py`、Evidence Package 1.1 Schema 与现有测试。

| 主题 | 当前实现 | 设计影响 |
|---|---|---|
| Event | 事件字典允许 `id/timestamp/event_time/observed_time/type/source/target/source_ref/detail/trace_id/span_id/parent_span_id/request_id/correlation_id/incident_id/source_id` 等字段。类型限 alert、probe_failure、dependency_error。 | 这是应用事件，不是 OTel Span。不能直接承载完整 OTel 语义。 |
| Resource | 无 Resource 对象，不解析 `service.name`、namespace 或 instance id。`source/target` 必须是 Neo4j 目录中既有实体 ID。 | 当前没有 OTel 实体映射层。属性相似度不能代替经过确认的身份映射。 |
| Span | 只有 Event 上可选的 trace/span/parent ID；没有 kind、时间区间、flags/state、attributes、events、links、status、scope 或 dropped counts。 | 将其称为 Span 会丢字段并混淆模型。 |
| 父关系 | 以 `(trace_id, span_id)` 查找 parent，发现引用缺失会记冲突；重复 tuple 会标冲突。没有 OTel 长度/全零校验、环检测或根数量校验。 | 需要单独的结构校验和完整性模型。缺父不能直接补造父节点。 |
| 时间 | 对输入时间做解析；部分候选选择依赖输入序列。没有强制跨服务时间严格递增。 | 不应以时间戳排序替代因果关系。保留观察时间和事件时间的区别。 |
| 静态图 | `graph_model.py` 提供服务、资源、团队和 `DEPENDS_ON`、`OWNED_BY` 等目录关系。 | 静态依赖边与运行时交互应分开表示。 |
| Evidence Package | 1.1 Schema 与 Sprint 1 verifier 适用于当前分析包；包可保存分析事件、图快照、identity checks 等。 | 如未来导出 OTel，须新版本或显式扩展 schema，并记录 mapping revision 和来源摘要。 |

现有正常 Replay 语义不应因 OTel 设计而改变。Sprint 2 不触碰已有 benchmark。

## 4. 建议的数据模型

选择独立的 `RuntimeSpan`、`RuntimeResource`、`SpanLink` 和派生 `RuntimeInteraction`。不把它们冒充现有 Event 或静态图关系。下列为设计草案，名称可在实现前调整。

### 4.1 RuntimeSpan

主键 `(trace_id, span_id)`；保存 parent span id、remote-parent 标记（协议/SDK 可提供时）、kind、name、start/end 纳秒、trace flags/state、status 与描述、属性、带时间戳的 Span Events、Links、dropped counts、InstrumentationScope、Resource 引用、来源/接收时间及原始载荷摘要。保留对重放有意义的原始值，不把未知字段静默丢弃。原始属性必须做敏感信息策略与脱敏。

父子关系只表达 Span 执行因果结构。异常是 Span Event，不能转成独立 Span 或根因。TraceId 分组本身不能证明遥测来自可信源。

### 4.2 RuntimeResource / CatalogMapping

Resource 快照与解析结果分开保存。候选逻辑服务键至少考虑受控 catalog/tenant scope、规范化 namespace（空值按规范处理）与 service.name。service.instance.id 单独识别实例。service.version、环境、deployment、cluster、Pod、容器等保留为 context，不自动创建新逻辑服务，也不丢弃。

建议的映射记录字段：`mapping_id`、目录 scope、精确 Resource selector、target service id、可选 instance policy/target、状态、有效时间、来源、创建/审核人和时间、revision/digest。映射采用追加修订，Evidence Package 固定引用具体 revision，便于历史复现。

解析规则：

1. 适用且已确认的精确映射可自动解析。
2. 经组织批准且唯一的稳定内部标识可按版本化规则解析。
3. namespace + name 在指定目录 scope 内唯一时可生成候选；是否自动确认须由组织策略明确设定并留记录。
4. 环境、集群、deployment 属性用于缩小候选范围，不单独证明服务身份。
5. 只有 service.name 或含混标签时只显示建议，要求人工确认；多候选标 AMBIGUOUS，无候选标 UNRESOLVED。不得 fuzzy 自动连图。

服务更名、namespace 空值、跨环境同名、多个 instance 和 version 变化都需要映射审计，不得覆盖旧证据中的解析结果。

### 4.3 RuntimeInteraction

它是从 Span 关系导出的、带来源引用的观察事实，不是静态依赖声明。

- 同一 TraceId 下的 CLIENT Span 与 SERVER Span，只有在 server 的 ParentSpanId 指向 client SpanId、双方解析到明确 Resource，且身份属性没有冲突时，才可生成配对的同步交互证据。SpanKind 的角色是配对线索，父关系是关联依据。若语义约定/仪表化方式未传播直接父关系，宁可保留单侧观察或待审，不强制猜配。
- 仅观察到 CLIENT 时显示 outbound observed / remote side unknown。仅观察到 SERVER 时显示 inbound observed / caller unknown。不能捏造另一侧 Span 或服务。
- INTERNAL parent-child 是服务内执行结构，不生成服务依赖边。异步 PRODUCER/CONSUMER、Span Link 保持独立的消息/因果关系，不混成同步 RPC。
- 服务间交互聚合可按逻辑服务展示，同时允许 drill-down 到具体实例、Span 和 attempts。相同逻辑服务的两个实例之间不要冒出自依赖服务边。
- 重试 Span 保持为独立 attempt。仅在标准属性或可审计规则证明其属于同一逻辑请求时分组，仍保留每次 attempt 的 Span 引用与先后不确定性。
- HTTP 状态、Span Status、错误事件和依赖交互分别呈现。任何一个都不自动升级为根因断言。

## 5. OTel 到 ServiceImpact 字段映射草案

| OTel 字段 | 目标 | 映射/注意事项 |
|---|---|---|
| Resource `service.name`、`service.namespace` | Resource snapshot + CatalogMapping 候选 | 规范化后按目录 scope 查找。冲突/多匹配时不关联。 |
| Resource `service.instance.id` | `RuntimeResource.instance_key` | 仅标实例，不替代逻辑服务。注意隐私。 |
| Resource `service.version`、deployment/env/cluster/k8s attrs | Resource context | 保留原属性和语义版本；用于过滤/审计，不默认当唯一键。 |
| TraceId、SpanId | RuntimeSpan 主键 | 验证长度、非零；存标准化 hex 与原始格式策略。 |
| ParentSpanId、IsParentRemote | Parent relation | 只在同 TraceId 内解析。缺引用是片段证据，不合成父 Span。 |
| SpanKind、name | Span operation role | 语义引导交互类型和展示，不独自断定服务边。 |
| Start/End Timestamp | Span interval | 保存高精度；检查 end >= start。跨进程时间不作为因果证明。 |
| Status / attributes / HTTP status | Span result details | 各自保存。status/error 不是根因。 |
| Span Events / exception event | Span child annotations | 保留时间与属性，不制造独立服务交互。 |
| Links | 独立 SpanLink | 可多对多和跨 Trace。不可把 link 改写为 parent 或 TraceId 合并。 |
| TraceFlags、TraceState | Trace context/provenance | 用于展示 sampling/context，不解释为完整性证明。 |
| dropped counts | completeness signals | 非零意味着有字段/事件/链接丢失提示。 |
| InstrumentationScope | Span instrumentation context | 保留 name/version/schema URL，供约定兼容和排障。 |
| OTLP ResourceSpans/ScopeSpans envelope | ingest batch metadata | 只表示传输批次分组，不把 envelope 当业务关系。 |

## 6. 20 项语义与对抗测试矩阵

该矩阵是后续实现的验收设计，不代表本轮已运行这些测试。除 T09/T20 明确结构错误外，片段完整性默认 UNKNOWN，除非测试输入提供可信采集闭合信号。

| ID | 输入情境 | 预期关系/状态 | 禁止推断 | UI/验证呈现 |
|---|---|---|---|---|
| T01 | 同 Trace，CLIENT parent 与 SERVER child，两个 Resource 都已确认且不同服务 | 一条有双 Span 来源的观察同步交互 | 不断言任何一端是根因 | 显示 caller/server、mapping revision、Span 对 |
| T02 | 仅 CLIENT 可见 | outbound-only，远端未观察 | 不补 SERVER Span 或依赖证明 | 标注 remote side unknown |
| T03 | 仅 SERVER 可见 | inbound-only，caller unknown | 不补 CLIENT 或 caller | 显示入站 Span 与缺失端 |
| T04 | 同服务 INTERNAL 父子 | 仅服务内执行层级 | 不生成 `DEPENDS_ON` | 显示同服务子 Span |
| T05 | 同 service.name、不同 instance id | 同一逻辑服务下两个实例 | 不合并实例 | 逻辑服务分组下分别显示实例 |
| T06 | 同名服务位于不同环境 | 依据明确 mapping 分开解析或待审 | 不跨环境自动合并/拆分 | 展示环境并要求确认 |
| T07 | 同 Trace 存在 Span Link | 额外 link，保留 link attributes | 不转为 parent-child | 显示虚线/独立 link 类型 |
| T08 | PRODUCER 与 CONSUMER 由 link 关联 | 异步消息/因果关系 | 不当同步 RPC | 显示消息关系与各自时间区间 |
| T09 | 同 TraceId 有多个根候选 | 结构歧义/冲突，阻断自动合并 | 不选一个作为真根 | 列出多个片段及冲突 |
| T10 | ParentSpanId 格式有效但父记录缺失 | 结构可接受、完整性 PARTIAL | 不合成父 Span 或删掉缺口 | 标出 missing parent reference |
| T11 | 采样/导出缺失导致中间服务 Span 不在输入 | 有观测路径缺口；完整性 PARTIAL 或 UNKNOWN | 不宣称该服务未参与 | “当前记录未包含”，附窗口/来源 |
| T12 | HTTP client 重试，多次 Span 与 resend_count | 保留各 attempt；按明确规则可分组 | 不压成一次调用或单根因 | attempt 列表，保留原 Span |
| T13 | HTTP 503 / Span Error | 显示操作/响应错误事实 | 不把 503 当根因 | 分别显示 client/server 侧 status 与 HTTP code |
| T14 | timeout 与取消 | 按实际 status/exception 保留两种结果 | 不把取消等价服务故障 | 展示错误类型和原始事件 |
| T15 | Resource 缺 service.name 或 namespace | UNRESOLVED 或有限候选 | 不从 Pod 名猜服务 | 展示缺失属性和待映射状态 |
| T16 | service.name 未映射到目录 | UNRESOLVED | 不 fuzzy 自动连接服务 | 允许人工审核并留 revision |
| T17 | 一个逻辑服务多个 instance id | 一逻辑服务，多实例记录 | 不创建重复逻辑服务 | 展示实例列表与各 Span |
| T18 | Link 指向另一个 TraceId | 两个 Trace 保持独立，保留跨 Trace link | 不合并 TraceId | 两条 Trace 与外链 |
| T19 | 同父多个 Span 时间区间重叠 | 并行/重叠 siblings | 不按时间伪造严格串行 | 时间线重叠，因果边来自 parent |
| T20 | 全零/错误长度 ID、父循环、同键冲突记录 | INVALID/CONFLICT；拒绝关系派生 | 不修补为可信身份或根 | 错误路径、Span key 和输入来源 |

额外配对对抗覆盖应在 T01 实现用例里加入：CLIENT/SERVER 属性所指服务冲突、相同 trace 但 parent 不匹配，以及相同的 caller/service 属性却不同 TraceId。以上均不得强行配对。

## 7. 竞争产品与差异化检验

### Jaeger 与 Grafana Tempo

Jaeger 已有 OTLP 接收、Trace Gantt/图/火焰图/JSON、Span Links 和多种采样能力。它的 System Architecture 服务图呈现观测到的一跳交互；其 Deep Dependency Graph 则从查询结果构造经过 focal service 的传递图。故“把 Trace 和服务图放在一起”本身不是差异。[Jaeger Features 2.23](https://www.jaegertracing.io/docs/2.23/features/) Grafana Tempo 也提供 TraceQL 和 service graph 集成，后者依赖配置好 metrics-generator/采集流水线。[Tempo TraceQL](https://grafana.com/docs/tempo/latest/traceql/)，[Grafana service graph](https://grafana.com/docs/grafana/latest/datasources/tempo/service-graph/)

### Backstage

Backstage Catalog 可维护实体身份、owner 和声明关系，适合作为静态目录/责任边界来源。它不等同于实时 Trace 后端，实时视图依赖插件或其它数据源。[Catalog graph](https://backstage.io/docs/features/software-catalog/creating-the-catalog-graph/)，[well-known relations](https://backstage.io/docs/features/software-catalog/well-known-relations/)

### Karto 与 OpsVault

Karto 投稿展示了精确 mapping、每条图边指向具体 tool call、缺失时返回 partial path、带 SHA-256 的可携带证据以及浏览器回放。它报告的 benchmark 是作者自建测试结果，适合作为可检查设计案例，不能当作独立复现的通用改善幅度。[Karto 投稿](https://devpost.com/software/karto) 本次可检查到投稿提供的叙述、功能说明和视频/演示入口，没有将其自报数字视为独立验证。

OpsVault 投稿展示的方案包括告警风暴、部署/配置/服务依赖/Runbook 关系、漂移隔离及浏览器 WASM Studio。641 alerts、单一 root commit、资源用量及覆盖规模均为投稿者声明。本次没有对其完整仓库和数据集逐项独立复现，因此应按项目自述引用。[OpsVault 投稿](https://devpost.com/software/opsvault)

Vine Context 与 MyHealthCoach/Klarbefund 属于获奖项目，但其主要亮点不是 OTel Trace identity audit。本设计不为追逐获奖特性而引入多 Agent 同步或健康数据体验。可把其共同启示限于“有具体失败场景、原始证据可追溯、演示可自行验证”。[Neo4j 官方获奖公告](https://neo4j.com/blog/graph-database/announcing-the-winners-of-the-relate-hackathon-2026/)

### ServiceImpact 可能的立足点

可验证的方向是：将声明依赖、已观测交互、服务映射修订、证据完整性和历史 Evidence Package 放进同一个审计/回放工作流，明确显示 declared-but-not-observed、observed-but-undeclared、unresolved 与 data-window gaps。必须用“在提供窗口内未观察到”，不能说依赖不存在。还需要 operator-confirmed identity mapping 和可重放导出，避免和 Jaeger/Tempo 的 Trace UX 重复。

## 8. 包兼容、实施范围与成本

建议 OTel 支持以独立 schema feature/version 增量加入。Evidence Package 1.1 既有字段及正常 replay 应保持不变。新包要携带 OTel schema/semconv 版本、原始 Span key、Resource snapshot、mapping id/revision、导入来源、采集窗口、完整性状态、丢失提示与脱敏说明。旧 verifier 不应默默忽略这些字段并仍声称全验证；要么识别新 schema，要么给出受控不支持版本结果。

**粗略工程范围判断（规划估算，非测量数据）：**

| 阶段 | 范围 | 估计 |
|---|---|---|
| Sprint 3 小 PoC | 合成 OTLP 输入、独立 Span/Resource/Link 模型、严格身份映射、20 项语义测试的第一批、JSON/CLI 结果 | 约 1 个工程 Sprint |
| 后续可携带证据 | 新包版本、映射 revision 固化、Verifier 兼容、回放/反例测试 | 约 1 个 Sprint |
| 有限 UI/操作审核 | 未解析映射审核、过滤窗口、观察边/静态边对照、错误路径与证据 drill-down | 约 1 个 Sprint |
| 生产 Connector | Collector/OTLP 接入、认证、脱敏、背压、重试、观测、部署与兼容 | 另行估算，当前不建议承诺 |

团队规模、现有 UI 技术栈、数据存储和安全要求未核实，上表只是量级。先做离线 PoC 可以避免过早背负 Connector 的运行与安全成本。

## 9. 明确回答

1. **现有 Event 能否直接承载 OTel Span？** 不适合作为最终模型。当前 Event 是稀疏应用事件，没有 Resource、SpanKind、Links、Span Events、status、scope、Dropped counts 等结构。可以暂时作为导入适配的中间输入，但应保持独立 RuntimeSpan 数据模型。
2. **资源身份冲突/未知如何展示？** 精确已审核映射才连目录；多匹配为 AMBIGUOUS、无匹配或属性缺失为 UNRESOLVED。展示原始/脱敏 Resource 属性、scope、候选依据、来源和 mapping revision。建议人工审核，不 fuzzy 自动 join。
3. **谁维护 mapping？** 由有目录维护权限的服务 owner 或平台/可观测性维护者审核；规则、提出者、审核者、时间、有效区间和 revision 追加保存。导入者不能把自己的猜测写为已确认映射。
4. **服务更名/合并/环境/多个实例怎么处理？** 更名通过新旧映射修订和有效期保留历史；合并/拆分需显式审核，不改写历史证据。环境作为部署范围，默认不等于服务身份。多个 instance id 归属同一逻辑服务但各自保留。跨租户/目录 scope 不自动折叠。
5. **父关系、SpanKind、时间冲突怎么裁决？** 同 TraceId 的 ParentSpanId 提供执行因果结构；kind 帮助分类。时间只表示区间，不推翻 parent/link，也不证明跨机器因果。遇到属性与父关系冲突，保留原记录、标 conflict 并不派生受支持服务边。
6. **Span Status/异常/HTTP 5xx 是否足以断根因？** 否。它们描述操作结果或事件。只能作为候选线索；根因需独立的时间、部署、依赖、配置或其他可追溯证据及明确推理规则。
7. **缺失父 Span 能否断言 Trace 不完整？** 对该片段而言，若引用有效但记录缺失，可说当前收到的集合缺 parent，标 PARTIAL。不能断言因果链或完整事故记录。所有已到的 parent 都存在也无法证明完整，通常是 UNKNOWN。
8. **采样/过滤导致缺口怎么表达？** 保存 TraceFlags、SDK/Collector 来源线索、Dropped counts、查询条件/时间窗和 Collector 可提供的过滤/丢失统计。将完整性标 PARTIAL 或 UNKNOWN，UI 使用“在当前提供记录中未观察到”，不将空白当作不存在。
9. **与 Jaeger/Tempo/Backstage 的差异如何验证？** 用同一合成/公开样例对照服务映射审核、静态声明与运行观察分歧、已知采集缺口和可携带回放证据。展示每个判断的源 Span/映射版本和反例。若仅 Trace 搜索、拓扑和告警排名，则不足以区别已有工具。
10. **Sprint 3 是否值得？** 值得做有限离线 PoC，暂不做 OTel Connector。退出门槛为 20 类语义用例、无身份冲突自动配对、无未知身份误连、无根因越权结论、Evidence Package 可回放且原有 benchmark/replay 不变。未达门槛不扩展为生产接入。

## 10. ADR

**ADR-0022-01 — 独立 OTel 运行时证据模型**

- **状态：** Proposed
- **决策：** 独立保存 Resource、RuntimeSpan、SpanLink 和派生 RuntimeInteraction。静态目录关系不被 OTel 事实覆盖；映射版本固定在证据记录中。未知和冲突关系保留为未解析/冲突，不自动连接或断根因。
- **原因：** 现有 Event 结构不能无损表达 OTel Span 语义；Span 时间、父关系、Links、Resource identity 与状态有不同含义。直接复用会模糊因果、完整性和目录身份。
- **替代方案：** A) 给 Event 加大量 OTel 字段，短期改动较少但会引入稀疏字段、关系语义混用与 schema 复杂度。B) 新建独立模型，边界清晰但需要新导入/包版本和映射机制。选择 B。
- **后果：** 增加映射审核、版本化和验证工作；需要兼容旧包。获得对静态与运行时证据分别审计和回放的边界。Connector 仍延期。
- **重新评估条件：** 如果离线 PoC 无法从声明/观察差异与证据映射审核中展现 Jaeger/Tempo + Catalog 无法覆盖的审计价值，则停止扩大范围。

## 参考资料

- [OpenTelemetry Specification releases](https://github.com/open-telemetry/opentelemetry-specification/releases)
- [OTLP Specification](https://opentelemetry.io/docs/specs/otlp/)
- [Trace Data Model](https://opentelemetry.io/docs/specs/otel/trace/data-model/)
- [Tracing API](https://opentelemetry.io/docs/specs/otel/trace/api/)
- [Tracing SDK](https://opentelemetry.io/docs/specs/otel/trace/sdk/)
- [Service resource conventions](https://opentelemetry.io/docs/specs/semconv/resource/service/)
- [HTTP Span conventions](https://opentelemetry.io/docs/specs/semconv/http/http-spans/)
- [Collector components](https://opentelemetry.io/docs/collector/components/)
- [Jaeger Features 2.23](https://www.jaegertracing.io/docs/2.23/features/)
- [Grafana Tempo TraceQL](https://grafana.com/docs/tempo/latest/traceql/) and [Service Graph](https://grafana.com/docs/grafana/latest/datasources/tempo/service-graph/)
- [Backstage catalog graph](https://backstage.io/docs/features/software-catalog/creating-the-catalog-graph/)
- [Karto Devpost](https://devpost.com/software/karto)
- [OpsVault Devpost](https://devpost.com/software/opsvault)
- [Neo4j Relate Hackathon winner announcement](https://neo4j.com/blog/graph-database/announcing-the-winners-of-the-relate-hackathon-2026/)
