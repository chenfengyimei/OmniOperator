// Usage generated from the current CLI parser. The counts are checked in the WorkWeb contracts.
export const offlineFamilies = [
  {
    "id": "instance",
    "title": "实例与安装",
    "prerequisite": "初始化使用空目录。数据库诊断要求独占实例目录。",
    "readback": "核对退出码、实例标识、schema 与安装收据。",
    "commands": [
      {
        "name": "init",
        "usage": "python -m omni.composition.cli [--home <实例目录>] init [-h]",
        "help": "python -m omni.composition.cli init --help"
      },
      {
        "name": "doctor",
        "usage": "python -m omni.composition.cli [--home <实例目录>] doctor [-h]",
        "help": "python -m omni.composition.cli doctor --help"
      },
      {
        "name": "installation",
        "usage": "python -m omni.composition.cli [--home <实例目录>] installation [-h] [--sha256 SHA256] [--dependency-bundle DEPENDENCY_BUNDLE] [--dependency-sha256 DEPENDENCY_SHA256] [--purge-data] {verify,seal,artifact,stage,prepare,switch-plan,switch,install,migrate,current,uninstall,environment,rollback,backup,rollback-check,status,smoke} [artifact]",
        "help": "python -m omni.composition.cli installation --help"
      }
    ]
  },
  {
    "id": "local-index",
    "title": "索引与向量",
    "prerequisite": "离线索引维护要求独占实例。向量变更在下一次启动时采用。",
    "readback": "检查索引结果、组件状态与向量包校验凭据。",
    "commands": [
      {
        "name": "indexes",
        "usage": "python -m omni.composition.cli [--home <实例目录>] indexes [-h] {check,rebuild}",
        "help": "python -m omni.composition.cli indexes --help"
      },
      {
        "name": "vectors",
        "usage": "python -m omni.composition.cli [--home <实例目录>] vectors [-h] {inspect,configure,disable} ...",
        "help": "python -m omni.composition.cli vectors --help"
      },
      {
        "name": "vectors inspect",
        "usage": "python -m omni.composition.cli [--home <实例目录>] vectors inspect [-h] bundle",
        "help": "python -m omni.composition.cli vectors inspect --help"
      },
      {
        "name": "vectors configure",
        "usage": "python -m omni.composition.cli [--home <实例目录>] vectors configure [-h] --sha256 SHA256 bundle",
        "help": "python -m omni.composition.cli vectors configure --help"
      },
      {
        "name": "vectors disable",
        "usage": "python -m omni.composition.cli [--home <实例目录>] vectors disable [-h]",
        "help": "python -m omni.composition.cli vectors disable --help"
      }
    ]
  },
  {
    "id": "release",
    "title": "发布与服务",
    "prerequisite": "操作前核对拟作用目录、服务归属和计划。使用已验证的候选与备份。",
    "readback": "回读包哈希、计划身份、服务状态和就绪回执。",
    "commands": [
      {
        "name": "release",
        "usage": "python -m omni.composition.cli [--home <实例目录>] release [-h] {plan,online-plan,recovery-plan,prepare,prepare-online,select,inspect,abandon} ...",
        "help": "python -m omni.composition.cli release --help"
      },
      {
        "name": "release plan",
        "usage": "python -m omni.composition.cli [--home <实例目录>] release plan [-h] source request output",
        "help": "python -m omni.composition.cli release plan --help"
      },
      {
        "name": "release online-plan",
        "usage": "python -m omni.composition.cli [--home <实例目录>] release online-plan [-h] source request output",
        "help": "python -m omni.composition.cli release online-plan --help"
      },
      {
        "name": "release recovery-plan",
        "usage": "python -m omni.composition.cli [--home <实例目录>] release recovery-plan [-h] source request output",
        "help": "python -m omni.composition.cli release recovery-plan --help"
      },
      {
        "name": "release prepare",
        "usage": "python -m omni.composition.cli [--home <实例目录>] release prepare [-h] --approve APPROVE plan",
        "help": "python -m omni.composition.cli release prepare --help"
      },
      {
        "name": "release prepare-online",
        "usage": "python -m omni.composition.cli [--home <实例目录>] release prepare-online [-h] --approve APPROVE plan",
        "help": "python -m omni.composition.cli release prepare-online --help"
      },
      {
        "name": "release select",
        "usage": "python -m omni.composition.cli [--home <实例目录>] release select [-h] --approve APPROVE [--source-operation SOURCE_OPERATION] [--admin-socket ADMIN_SOCKET] [--admin-bundle-sha256 ADMIN_BUNDLE_SHA256] plan",
        "help": "python -m omni.composition.cli release select --help"
      },
      {
        "name": "release inspect",
        "usage": "python -m omni.composition.cli [--home <实例目录>] release inspect [-h] plan",
        "help": "python -m omni.composition.cli release inspect --help"
      },
      {
        "name": "release abandon",
        "usage": "python -m omni.composition.cli [--home <实例目录>] release abandon [-h] --approve APPROVE plan",
        "help": "python -m omni.composition.cli release abandon --help"
      },
      {
        "name": "service",
        "usage": "python -m omni.composition.cli [--home <实例目录>] service [-h] {control-plan,apply-control,inspect-control,reconcile-control,cancel-control,capture,admin-bundle,plan,materialize,verify,status,operation-plan,apply-operation,inspect-operation,reconcile-operation,cancel-operation} ...",
        "help": "python -m omni.composition.cli service --help"
      },
      {
        "name": "service control-plan",
        "usage": "python -m omni.composition.cli [--home <实例目录>] service control-plan [-h] bundle {start,stop} output",
        "help": "python -m omni.composition.cli service control-plan --help"
      },
      {
        "name": "service apply-control",
        "usage": "python -m omni.composition.cli [--home <实例目录>] service apply-control [-h] [--admin-socket ADMIN_SOCKET] [--admin-bundle-sha256 ADMIN_BUNDLE_SHA256] --approve APPROVE control_plan",
        "help": "python -m omni.composition.cli service apply-control --help"
      },
      {
        "name": "service inspect-control",
        "usage": "python -m omni.composition.cli [--home <实例目录>] service inspect-control [-h] control_plan",
        "help": "python -m omni.composition.cli service inspect-control --help"
      },
      {
        "name": "service reconcile-control",
        "usage": "python -m omni.composition.cli [--home <实例目录>] service reconcile-control [-h] [--admin-socket ADMIN_SOCKET] [--admin-bundle-sha256 ADMIN_BUNDLE_SHA256] control_plan",
        "help": "python -m omni.composition.cli service reconcile-control --help"
      },
      {
        "name": "service cancel-control",
        "usage": "python -m omni.composition.cli [--home <实例目录>] service cancel-control [-h] control_plan",
        "help": "python -m omni.composition.cli service cancel-control --help"
      },
      {
        "name": "service capture",
        "usage": "python -m omni.composition.cli [--home <实例目录>] service capture [-h] output",
        "help": "python -m omni.composition.cli service capture --help"
      },
      {
        "name": "service admin-bundle",
        "usage": "python -m omni.composition.cli [--home <实例目录>] service admin-bundle [-h] destination",
        "help": "python -m omni.composition.cli service admin-bundle --help"
      },
      {
        "name": "service plan",
        "usage": "python -m omni.composition.cli [--home <实例目录>] service plan [-h] request runtime output",
        "help": "python -m omni.composition.cli service plan --help"
      },
      {
        "name": "service materialize",
        "usage": "python -m omni.composition.cli [--home <实例目录>] service materialize [-h] plan destination",
        "help": "python -m omni.composition.cli service materialize --help"
      },
      {
        "name": "service verify",
        "usage": "python -m omni.composition.cli [--home <实例目录>] service verify [-h] bundle",
        "help": "python -m omni.composition.cli service verify --help"
      },
      {
        "name": "service status",
        "usage": "python -m omni.composition.cli [--home <实例目录>] service status [-h] bundle",
        "help": "python -m omni.composition.cli service status --help"
      },
      {
        "name": "service operation-plan",
        "usage": "python -m omni.composition.cli [--home <实例目录>] service operation-plan [-h] bundle {install,uninstall} output",
        "help": "python -m omni.composition.cli service operation-plan --help"
      },
      {
        "name": "service apply-operation",
        "usage": "python -m omni.composition.cli [--home <实例目录>] service apply-operation [-h] [--admin-socket ADMIN_SOCKET] [--admin-bundle-sha256 ADMIN_BUNDLE_SHA256] --approve APPROVE operation_plan",
        "help": "python -m omni.composition.cli service apply-operation --help"
      },
      {
        "name": "service inspect-operation",
        "usage": "python -m omni.composition.cli [--home <实例目录>] service inspect-operation [-h] operation_plan",
        "help": "python -m omni.composition.cli service inspect-operation --help"
      },
      {
        "name": "service reconcile-operation",
        "usage": "python -m omni.composition.cli [--home <实例目录>] service reconcile-operation [-h] [--admin-socket ADMIN_SOCKET] [--admin-bundle-sha256 ADMIN_BUNDLE_SHA256] operation_plan",
        "help": "python -m omni.composition.cli service reconcile-operation --help"
      },
      {
        "name": "service cancel-operation",
        "usage": "python -m omni.composition.cli [--home <实例目录>] service cancel-operation [-h] operation_plan",
        "help": "python -m omni.composition.cli service cancel-operation --help"
      },
      {
        "name": "exchange",
        "usage": "python -m omni.composition.cli [--home <实例目录>] exchange [-h] {plan,admin-phase,isolation-plan,apply-isolation,rescue-plan,cleanup-plan,apply-cleanup,inspect-cleanup,reconcile-cleanup,cancel-cleanup,apply,resume,inspect,abandon} ...",
        "help": "python -m omni.composition.cli exchange --help"
      },
      {
        "name": "exchange plan",
        "usage": "python -m omni.composition.cli [--home <实例目录>] exchange plan [-h] [--administrators ADMINISTRATORS] release journal output",
        "help": "python -m omni.composition.cli exchange plan --help"
      },
      {
        "name": "exchange admin-phase",
        "usage": "python -m omni.composition.cli [--home <实例目录>] exchange admin-phase [-h] plan {source,target} output",
        "help": "python -m omni.composition.cli exchange admin-phase --help"
      },
      {
        "name": "exchange isolation-plan",
        "usage": "python -m omni.composition.cli [--home <实例目录>] exchange isolation-plan [-h] --reason REASON plan output",
        "help": "python -m omni.composition.cli exchange isolation-plan --help"
      },
      {
        "name": "exchange apply-isolation",
        "usage": "python -m omni.composition.cli [--home <实例目录>] exchange apply-isolation [-h] --approve APPROVE plan",
        "help": "python -m omni.composition.cli exchange apply-isolation --help"
      },
      {
        "name": "exchange rescue-plan",
        "usage": "python -m omni.composition.cli [--home <实例目录>] exchange rescue-plan [-h] plan request output",
        "help": "python -m omni.composition.cli exchange rescue-plan --help"
      },
      {
        "name": "exchange cleanup-plan",
        "usage": "python -m omni.composition.cli [--home <实例目录>] exchange cleanup-plan [-h] plan {source,target} output",
        "help": "python -m omni.composition.cli exchange cleanup-plan --help"
      },
      {
        "name": "exchange apply-cleanup",
        "usage": "python -m omni.composition.cli [--home <实例目录>] exchange apply-cleanup [-h] [--admin-socket ADMIN_SOCKET] [--admin-bundle-sha256 ADMIN_BUNDLE_SHA256] --approve APPROVE plan",
        "help": "python -m omni.composition.cli exchange apply-cleanup --help"
      },
      {
        "name": "exchange inspect-cleanup",
        "usage": "python -m omni.composition.cli [--home <实例目录>] exchange inspect-cleanup [-h] plan",
        "help": "python -m omni.composition.cli exchange inspect-cleanup --help"
      },
      {
        "name": "exchange reconcile-cleanup",
        "usage": "python -m omni.composition.cli [--home <实例目录>] exchange reconcile-cleanup [-h] [--admin-socket ADMIN_SOCKET] [--admin-bundle-sha256 ADMIN_BUNDLE_SHA256] plan",
        "help": "python -m omni.composition.cli exchange reconcile-cleanup --help"
      },
      {
        "name": "exchange cancel-cleanup",
        "usage": "python -m omni.composition.cli [--home <实例目录>] exchange cancel-cleanup [-h] plan",
        "help": "python -m omni.composition.cli exchange cancel-cleanup --help"
      },
      {
        "name": "exchange apply",
        "usage": "python -m omni.composition.cli [--home <实例目录>] exchange apply [-h] [--admin-socket ADMIN_SOCKET] [--admin-bundle-sha256 ADMIN_BUNDLE_SHA256] --approve APPROVE plan",
        "help": "python -m omni.composition.cli exchange apply --help"
      },
      {
        "name": "exchange resume",
        "usage": "python -m omni.composition.cli [--home <实例目录>] exchange resume [-h] [--admin-socket ADMIN_SOCKET] [--admin-bundle-sha256 ADMIN_BUNDLE_SHA256] --approve APPROVE plan",
        "help": "python -m omni.composition.cli exchange resume --help"
      },
      {
        "name": "exchange inspect",
        "usage": "python -m omni.composition.cli [--home <实例目录>] exchange inspect [-h] plan",
        "help": "python -m omni.composition.cli exchange inspect --help"
      },
      {
        "name": "exchange abandon",
        "usage": "python -m omni.composition.cli [--home <实例目录>] exchange abandon [-h] --approve APPROVE plan",
        "help": "python -m omni.composition.cli exchange abandon --help"
      }
    ]
  },
  {
    "id": "restore",
    "title": "备份、恢复与对象",
    "prerequisite": "维护真实实例的数据前先核对目标与备份。恢复使用新目录。",
    "readback": "检查备份清单和校验值、恢复预检、对象引用与清理计划回执。",
    "commands": [
      {
        "name": "backup",
        "usage": "python -m omni.composition.cli [--home <实例目录>] backup [-h] destination",
        "help": "python -m omni.composition.cli backup --help"
      },
      {
        "name": "restore",
        "usage": "python -m omni.composition.cli [--home <实例目录>] restore [-h] source destination",
        "help": "python -m omni.composition.cli restore --help"
      },
      {
        "name": "objects",
        "usage": "python -m omni.composition.cli [--home <实例目录>] objects [-h] {check,gc-plan,gc-apply} ...",
        "help": "python -m omni.composition.cli objects --help"
      },
      {
        "name": "objects check",
        "usage": "python -m omni.composition.cli [--home <实例目录>] objects check [-h]",
        "help": "python -m omni.composition.cli objects check --help"
      },
      {
        "name": "objects gc-plan",
        "usage": "python -m omni.composition.cli [--home <实例目录>] objects gc-plan [-h] output",
        "help": "python -m omni.composition.cli objects gc-plan --help"
      },
      {
        "name": "objects gc-apply",
        "usage": "python -m omni.composition.cli [--home <实例目录>] objects gc-apply [-h] plan",
        "help": "python -m omni.composition.cli objects gc-apply --help"
      }
    ]
  },
  {
    "id": "body-retention",
    "title": "执行正文保留",
    "prerequisite": "从预览和复核计划开始。执行需要原计划和已验证的清理前快照。",
    "readback": "核对计划和快照标识、已处理与仍待处理的条目。",
    "commands": [
      {
        "name": "retention-preview",
        "usage": "python -m omni.composition.cli [--home <实例目录>] retention-preview [-h] [--after AFTER] [--limit LIMIT]",
        "help": "python -m omni.composition.cli retention-preview --help"
      },
      {
        "name": "retention-plan",
        "usage": "python -m omni.composition.cli [--home <实例目录>] retention-plan [-h] [--after AFTER] [--limit LIMIT] output",
        "help": "python -m omni.composition.cli retention-plan --help"
      },
      {
        "name": "retention-apply",
        "usage": "python -m omni.composition.cli [--home <实例目录>] retention-apply [-h] --backup BACKUP plan",
        "help": "python -m omni.composition.cli retention-apply --help"
      },
      {
        "name": "retention-cancel",
        "usage": "python -m omni.composition.cli [--home <实例目录>] retention-cancel [-h] --reason REASON plan",
        "help": "python -m omni.composition.cli retention-cancel --help"
      }
    ]
  },
  {
    "id": "audit-retention",
    "title": "审计保留",
    "prerequisite": "按空间核对保护条件。执行需要经过复核的计划与快照。",
    "readback": "读回实际处理数量、保护原因和已持久化的批次状态。",
    "commands": [
      {
        "name": "retention-audit-preview",
        "usage": "python -m omni.composition.cli [--home <实例目录>] retention-audit-preview [-h] --agent AGENT [--cursor CURSOR] [--limit LIMIT] [--as-of AS_OF]",
        "help": "python -m omni.composition.cli retention-audit-preview --help"
      },
      {
        "name": "retention-audit-plan",
        "usage": "python -m omni.composition.cli [--home <实例目录>] retention-audit-plan [-h] --agent AGENT [--cursor CURSOR] [--limit LIMIT] [--as-of AS_OF] output",
        "help": "python -m omni.composition.cli retention-audit-plan --help"
      },
      {
        "name": "retention-audit-apply",
        "usage": "python -m omni.composition.cli [--home <实例目录>] retention-audit-apply [-h] --backup BACKUP plan",
        "help": "python -m omni.composition.cli retention-audit-apply --help"
      },
      {
        "name": "retention-audit-cancel",
        "usage": "python -m omni.composition.cli [--home <实例目录>] retention-audit-cancel [-h] --reason REASON plan",
        "help": "python -m omni.composition.cli retention-audit-cancel --help"
      }
    ]
  },
  {
    "id": "event-retention",
    "title": "事件明细保留",
    "prerequisite": "只针对符合保留条件的事件明细。核对范围、计划与快照。",
    "readback": "核对批次身份、保留状态和已处理明细。",
    "commands": [
      {
        "name": "retention-events-preview",
        "usage": "python -m omni.composition.cli [--home <实例目录>] retention-events-preview [-h] --agent AGENT [--cursor CURSOR] [--limit LIMIT] [--as-of AS_OF]",
        "help": "python -m omni.composition.cli retention-events-preview --help"
      },
      {
        "name": "retention-events-plan",
        "usage": "python -m omni.composition.cli [--home <实例目录>] retention-events-plan [-h] --agent AGENT [--cursor CURSOR] [--limit LIMIT] [--as-of AS_OF] output",
        "help": "python -m omni.composition.cli retention-events-plan --help"
      },
      {
        "name": "retention-events-apply",
        "usage": "python -m omni.composition.cli [--home <实例目录>] retention-events-apply [-h] --backup BACKUP plan",
        "help": "python -m omni.composition.cli retention-events-apply --help"
      },
      {
        "name": "retention-events-cancel",
        "usage": "python -m omni.composition.cli [--home <实例目录>] retention-events-cancel [-h] --reason REASON plan",
        "help": "python -m omni.composition.cli retention-events-cancel --help"
      }
    ]
  },
  {
    "id": "reference-retention",
    "title": "对象引用保留",
    "prerequisite": "确认动作的外部结果与引用状态，再按已审计划操作。",
    "readback": "回读已释放的引用和保留原因。对象文件回收有单独回执。",
    "commands": [
      {
        "name": "retention-refs-preview",
        "usage": "python -m omni.composition.cli [--home <实例目录>] retention-refs-preview [-h] [--after AFTER] [--limit LIMIT]",
        "help": "python -m omni.composition.cli retention-refs-preview --help"
      },
      {
        "name": "retention-refs-plan",
        "usage": "python -m omni.composition.cli [--home <实例目录>] retention-refs-plan [-h] [--after AFTER] [--limit LIMIT] output",
        "help": "python -m omni.composition.cli retention-refs-plan --help"
      },
      {
        "name": "retention-refs-apply",
        "usage": "python -m omni.composition.cli [--home <实例目录>] retention-refs-apply [-h] --backup BACKUP plan",
        "help": "python -m omni.composition.cli retention-refs-apply --help"
      },
      {
        "name": "retention-refs-cancel",
        "usage": "python -m omni.composition.cli [--home <实例目录>] retention-refs-cancel [-h] --reason REASON plan",
        "help": "python -m omni.composition.cli retention-refs-cancel --help"
      }
    ]
  },
  {
    "id": "owner",
    "title": "所有者与诊断",
    "prerequisite": "使用本机所有者权限。凭据输出需保存在安全位置。",
    "readback": "核对会话生效和诊断包出口。令牌不要放入工作记录。",
    "commands": [
      {
        "name": "auth",
        "usage": "python -m omni.composition.cli [--home <实例目录>] auth [-h] [--rotate] [--url URL]",
        "help": "python -m omni.composition.cli auth --help"
      },
      {
        "name": "diagnostics",
        "usage": "python -m omni.composition.cli [--home <实例目录>] diagnostics [-h] [--offline] [--url URL] destination",
        "help": "python -m omni.composition.cli diagnostics --help"
      }
    ]
  },
  {
    "id": "online",
    "title": "启动与在线查询",
    "prerequisite": "启动使用指定实例目录。在线查询需要一个已启动、可达的实例。",
    "readback": "核对服务地址、就绪状态和返回的 HTTP 状态码。",
    "commands": [
      {
        "name": "serve",
        "usage": "python -m omni.composition.cli [--home <实例目录>] serve [-h] [--host HOST] [--port PORT] [--external-url EXTERNAL_URL] [--master-key-file MASTER_KEY_FILE] [--stdout-logs] [--omniweave-mode {off,observe,enabled,dispatch}] [--open-browser]",
        "help": "python -m omni.composition.cli serve --help"
      },
      {
        "name": "request",
        "usage": "python -m omni.composition.cli [--home <实例目录>] request [-h] [--url URL] path",
        "help": "python -m omni.composition.cli request --help"
      },
      {
        "name": "paired-executor",
        "usage": "python -m omni.composition.cli paired-executor [-h] --config CONFIG [--check]",
        "help": "python -m omni.composition.cli paired-executor --help"
      }
    ]
  }
];
