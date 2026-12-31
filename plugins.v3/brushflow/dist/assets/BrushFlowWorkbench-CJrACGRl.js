import { importShared } from './__federation_fn_import-JrT3xvdd.js';
import { _ as _export_sfc, c as cloneTask, a as capacityModeLabel, g as globalDeleteSections, n as normalizeTask, s as strictCapacityMode, l as lowYieldReclaimActive, b as canReclaimStalls, d as settingsIssue, e as settingsFromStatus, o as onDemandActive, r as retentionLabel, h as capacityModes, i as canReclaimLowYield, j as iyuuReclaimActive, v as validCleanupRoots, k as formatDateTime, u as unwrapResponse, m as stallReportText, p as capacitySkipGroups, t as taskStateMeta, q as globalDeleteSummary, f as formatBytes, w as formatDuration, x as torrentProgress, y as torrentStateLabel, z as admissionText, A as orderedIds, B as normalizeSettings } from './utils-_7z6G54M.js';

const {renderList:_renderList$3,Fragment:_Fragment$3,openBlock:_openBlock$6,createElementBlock:_createElementBlock$5,toDisplayString:_toDisplayString$5,createElementVNode:_createElementVNode$5,createCommentVNode:_createCommentVNode$5,createTextVNode:_createTextVNode$4} = await importShared('vue');


const _hoisted_1$5 = { class: "policy-rules" };
const _hoisted_2$5 = { key: 0 };


const _sfc_main$6 = {
  __name: 'PolicyRules',
  props: { sections: { type: Array, required: true } },
  setup(__props) {



// 数值与单位一起换行。站点配置和任务信息仅用 Vue 文本插值渲染。
const parts = line => line.split(/(\d+(?:\.\d+)? (?:GiB|KiB\/s|小时))/g);

return (_ctx, _cache) => {
  return (_openBlock$6(), _createElementBlock$5("dl", _hoisted_1$5, [
    (_openBlock$6(true), _createElementBlock$5(_Fragment$3, null, _renderList$3(__props.sections, (section) => {
      return (_openBlock$6(), _createElementBlock$5("div", {
        key: section.title,
        class: "policy-rules__row"
      }, [
        _createElementVNode$5("dt", null, _toDisplayString$5(section.title), 1),
        _createElementVNode$5("dd", null, [
          (_openBlock$6(true), _createElementBlock$5(_Fragment$3, null, _renderList$3(section.lines, (line) => {
            return (_openBlock$6(), _createElementBlock$5("div", { key: line }, [
              (_openBlock$6(true), _createElementBlock$5(_Fragment$3, null, _renderList$3(parts(line), (part, i) => {
                return (_openBlock$6(), _createElementBlock$5(_Fragment$3, { key: i }, [
                  (i % 2)
                    ? (_openBlock$6(), _createElementBlock$5("strong", _hoisted_2$5, _toDisplayString$5(part), 1))
                    : (_openBlock$6(), _createElementBlock$5(_Fragment$3, { key: 1 }, [
                        _createTextVNode$4(_toDisplayString$5(part), 1)
                      ], 64))
                ], 64))
              }), 128))
            ]))
          }), 128))
        ])
      ]))
    }), 128))
  ]))
}
}

};
const PolicyRules = /*#__PURE__*/_export_sfc(_sfc_main$6, [['__scopeId',"data-v-3924c22c"]]);

const {resolveComponent:_resolveComponent$5,openBlock:_openBlock$5,createBlock:_createBlock$5} = await importShared('vue');


const {computed: computed$4,ref: ref$4} = await importShared('vue');


const _sfc_main$5 = {
  __name: 'TagInput',
  props: { modelValue: { type: String, default: '' }, disabled: Boolean },
  emits: ['update:modelValue'],
  setup(__props, { emit: __emit }) {

const props = __props;
const emit = __emit;
const search = ref$4('');
const split = value => [...new Set((Array.isArray(value) ? value : [value]).flatMap(v => String(v || '').split(/[,，\n]/)).map(v => v.trim()).filter(Boolean))];
const values = computed$4(() => split(props.modelValue));
function update(value) { emit('update:modelValue', split(value).join(',')); }
function paste(event) {
  if (props.disabled) return
  const text = event.clipboardData?.getData('text') || '';
  if (!/[,，\n]/.test(text)) return
  event.preventDefault();
  update([...values.value, ...split(text)]);
  search.value = '';
}

return (_ctx, _cache) => {
  const _component_VCombobox = _resolveComponent$5("VCombobox");

  return (_openBlock$5(), _createBlock$5(_component_VCombobox, {
    "model-value": values.value,
    search: search.value,
    "onUpdate:search": _cache[0] || (_cache[0] = $event => ((search).value = $event)),
    disabled: __props.disabled,
    multiple: "",
    chips: "",
    "closable-chips": !__props.disabled,
    "onUpdate:modelValue": update,
    onPaste: paste
  }, null, 8, ["model-value", "search", "disabled", "closable-chips"]))
}
}

};

const {unref:_unref$3,toDisplayString:_toDisplayString$4,createTextVNode:_createTextVNode$3,resolveComponent:_resolveComponent$4,withCtx:_withCtx$4,createVNode:_createVNode$4,createElementVNode:_createElementVNode$4,openBlock:_openBlock$4,createBlock:_createBlock$4,createCommentVNode:_createCommentVNode$4,createElementBlock:_createElementBlock$4,withModifiers:_withModifiers$1} = await importShared('vue');


const _hoisted_1$4 = { class: "editor-section" };
const _hoisted_2$4 = { class: "editor-section__head" };
const _hoisted_3$3 = { class: "editor-switches" };
const _hoisted_4$3 = { class: "editor-section" };
const _hoisted_5$3 = { class: "editor-section" };
const _hoisted_6$3 = { class: "editor-section" };
const _hoisted_7$3 = { class: "editor-switches" };
const _hoisted_8$3 = { class: "editor-section" };
const _hoisted_9$3 = { class: "editor-switches" };
const _hoisted_10$3 = { class: "editor-section" };
const _hoisted_11$3 = { class: "editor-section" };
const _hoisted_12$3 = { class: "editor-section" };
const _hoisted_13$3 = { class: "editor-section" };
const _hoisted_14$3 = { class: "editor-section__head" };
const _hoisted_15$3 = { class: "text-subtitle-1 font-weight-medium" };
const _hoisted_16$3 = { class: "text-body-2 text-medium-emphasis" };
const _hoisted_17$3 = { class: "policy-preview" };
const _hoisted_18$3 = { class: "d-flex align-center justify-space-between flex-wrap ga-2" };
const _hoisted_19$3 = { class: "font-weight-medium" };
const _hoisted_20$3 = {
  key: 0,
  class: "text-body-2 text-medium-emphasis mt-2"
};
const _hoisted_21$3 = { class: "mt-2" };
const _hoisted_22$3 = { class: "editor-section" };
const _hoisted_23$3 = {
  key: 0,
  class: "text-body-2 text-medium-emphasis"
};
const _hoisted_24$3 = { class: "editor-section" };
const _hoisted_25$3 = { class: "editor-section__head" };
const _hoisted_26$3 = { class: "text-body-2 text-medium-emphasis" };
const _hoisted_27$3 = { class: "editor-section" };
const _hoisted_28$3 = { class: "editor-switches" };
const {computed: computed$3,ref: ref$3,watch: watch$3} = await importShared('vue');

const {useDisplay: useDisplay$2} = await importShared('vuetify');


const _sfc_main$4 = {
  __name: 'TaskEditorDialog',
  props: {
  modelValue: { type: Boolean, default: false },
  task: { type: Object, default: () => ({}) },
  sites: { type: Array, default: () => [] },
  downloaders: { type: Array, default: () => [] },
  globalDynamicDelete: { type: Boolean, default: false },
  globalSettings: { type: Object, default: () => ({}) },
  saving: { type: Boolean, default: false },
},
  emits: ['update:modelValue', 'save', 'open-global'],
  setup(__props, { emit: __emit }) {

const props = __props;

const emit = __emit;
const display = useDisplay$2();
const formRef = ref$3(null);
const activeTab = ref$3('base');
const localTask = ref$3(cloneTask());

const dialogTitle = computed$3(() => (localTask.value.id ? '编辑刷流任务' : '新建刷流任务'));
const siteName = computed$3(() => props.sites.find(item => item.value === Number(localTask.value.site_id))?.title || '未选择');
const scheduleText = computed$3(() => localTask.value.cron || `每 ${localTask.value.brush_interval || 10} 分钟`);

const cleanupMode = computed$3(() => {
  if (props.globalDynamicDelete) return localTask.value.proxy_delete ? capacityModeLabel(props.globalSettings) : '不参与容量清理'
  if (props.globalSettings.guarded_delete_enabled) return '暂停自动删除'
  return localTask.value.proxy_delete ? '动态删种' : '按条件删除'
});
const effectiveRules = computed$3(() => globalDeleteSections(props.globalSettings, { ...normalizeTask(localTask.value), seed_time: null }));
const strict = computed$3(() => props.globalDynamicDelete && props.globalSettings.global_cleanup_mode === 'reclaim');

// 任务编辑期间可以进入全局设置，开启托管时同步沿用原有做种时长。
watch$3(() => props.globalDynamicDelete, enabled => {
  if (enabled && props.modelValue && localTask.value.min_seed_hours == null) {
    localTask.value.min_seed_hours = localTask.value.seed_time;
  }
});

// 每次打开弹窗都从服务端任务快照重新创建本地草稿。
watch$3(
  () => props.modelValue,
  visible => {
    if (!visible) return
    localTask.value = cloneTask(props.task);
    if (props.globalDynamicDelete && localTask.value.min_seed_hours == null) {
      localTask.value.min_seed_hours = localTask.value.seed_time;
    }
    activeTab.value = 'base';
  },
);

// 关闭编辑器并丢弃尚未保存的草稿。
function closeDialog() {
  emit('update:modelValue', false);
}

// 校验必填项后提交标准化任务数据。
async function saveTask() {
  const result = await formRef.value?.validate();
  if (result && !result.valid) return
  const payload = normalizeTask(localTask.value);
  if (props.globalDynamicDelete) payload.seed_time = null; // 合并旧时间字段，清空后可真正继承全局
  emit('save', payload);
}

return (_ctx, _cache) => {
  const _component_VToolbarTitle = _resolveComponent$4("VToolbarTitle");
  const _component_VSpacer = _resolveComponent$4("VSpacer");
  const _component_VBtn = _resolveComponent$4("VBtn");
  const _component_VToolbar = _resolveComponent$4("VToolbar");
  const _component_VDivider = _resolveComponent$4("VDivider");
  const _component_VTab = _resolveComponent$4("VTab");
  const _component_VTabs = _resolveComponent$4("VTabs");
  const _component_VChip = _resolveComponent$4("VChip");
  const _component_VTextField = _resolveComponent$4("VTextField");
  const _component_VCol = _resolveComponent$4("VCol");
  const _component_VSelect = _resolveComponent$4("VSelect");
  const _component_VRow = _resolveComponent$4("VRow");
  const _component_VSwitch = _resolveComponent$4("VSwitch");
  const _component_VWindowItem = _resolveComponent$4("VWindowItem");
  const _component_VBtnToggle = _resolveComponent$4("VBtnToggle");
  const _component_VWindow = _resolveComponent$4("VWindow");
  const _component_VSheet = _resolveComponent$4("VSheet");
  const _component_VForm = _resolveComponent$4("VForm");
  const _component_VCardText = _resolveComponent$4("VCardText");
  const _component_VCard = _resolveComponent$4("VCard");
  const _component_VDialog = _resolveComponent$4("VDialog");

  return (_openBlock$4(), _createBlock$4(_component_VDialog, {
    "model-value": __props.modelValue,
    scrollable: "",
    fullscreen: _unref$3(display).smAndDown.value,
    "max-width": "74rem",
    "onUpdate:modelValue": _cache[51] || (_cache[51] = value => emit('update:modelValue', value))
  }, {
    default: _withCtx$4(() => [
      _createVNode$4(_component_VCard, { class: "brushflow-editor" }, {
        default: _withCtx$4(() => [
          _createVNode$4(_component_VToolbar, {
            color: "transparent",
            density: "comfortable",
            class: "brushflow-editor__toolbar"
          }, {
            default: _withCtx$4(() => [
              _createVNode$4(_component_VToolbarTitle, null, {
                default: _withCtx$4(() => [
                  _createTextVNode$3(_toDisplayString$4(dialogTitle.value), 1)
                ]),
                _: 1
              }),
              _createVNode$4(_component_VSpacer),
              _createVNode$4(_component_VBtn, {
                color: "primary",
                variant: "flat",
                "prepend-icon": "mdi-content-save",
                loading: __props.saving,
                onClick: saveTask
              }, {
                default: _withCtx$4(() => [...(_cache[52] || (_cache[52] = [
                  _createTextVNode$3(" 保存任务 ", -1)
                ]))]),
                _: 1
              }, 8, ["loading"]),
              _createVNode$4(_component_VBtn, {
                icon: "mdi-close",
                variant: "text",
                "aria-label": "关闭",
                onClick: closeDialog
              })
            ]),
            _: 1
          }),
          _createVNode$4(_component_VDivider),
          _createVNode$4(_component_VCardText, { class: "brushflow-editor__body" }, {
            default: _withCtx$4(() => [
              _createVNode$4(_component_VForm, {
                ref_key: "formRef",
                ref: formRef,
                class: "brushflow-editor__form",
                onSubmit: _withModifiers$1(saveTask, ["prevent"])
              }, {
                default: _withCtx$4(() => [
                  _createVNode$4(_component_VTabs, {
                    modelValue: activeTab.value,
                    "onUpdate:modelValue": _cache[0] || (_cache[0] = $event => ((activeTab).value = $event)),
                    direction: _unref$3(display).mdAndUp.value ? 'vertical' : 'horizontal',
                    color: "primary",
                    class: "brushflow-editor__tabs"
                  }, {
                    default: _withCtx$4(() => [
                      _createVNode$4(_component_VTab, {
                        value: "base",
                        "prepend-icon": "mdi-calendar-clock"
                      }, {
                        default: _withCtx$4(() => [...(_cache[53] || (_cache[53] = [
                          _createTextVNode$3("基础与调度", -1)
                        ]))]),
                        _: 1
                      }),
                      _createVNode$4(_component_VTab, {
                        value: "selection",
                        "prepend-icon": "mdi-filter-cog-outline"
                      }, {
                        default: _withCtx$4(() => [...(_cache[54] || (_cache[54] = [
                          _createTextVNode$3("选种规则", -1)
                        ]))]),
                        _: 1
                      }),
                      _createVNode$4(_component_VTab, {
                        value: "limits",
                        "prepend-icon": "mdi-gauge"
                      }, {
                        default: _withCtx$4(() => [...(_cache[55] || (_cache[55] = [
                          _createTextVNode$3("运行限额", -1)
                        ]))]),
                        _: 1
                      }),
                      _createVNode$4(_component_VTab, {
                        value: "delete",
                        "prepend-icon": "mdi-delete-clock-outline"
                      }, {
                        default: _withCtx$4(() => [...(_cache[56] || (_cache[56] = [
                          _createTextVNode$3("删种规则", -1)
                        ]))]),
                        _: 1
                      }),
                      _createVNode$4(_component_VTab, {
                        value: "advanced",
                        "prepend-icon": "mdi-tune-variant"
                      }, {
                        default: _withCtx$4(() => [...(_cache[57] || (_cache[57] = [
                          _createTextVNode$3("高级", -1)
                        ]))]),
                        _: 1
                      })
                    ]),
                    _: 1
                  }, 8, ["modelValue", "direction"]),
                  _createVNode$4(_component_VDivider, {
                    vertical: _unref$3(display).mdAndUp.value
                  }, null, 8, ["vertical"]),
                  _createVNode$4(_component_VWindow, {
                    modelValue: activeTab.value,
                    "onUpdate:modelValue": _cache[50] || (_cache[50] = $event => ((activeTab).value = $event)),
                    touch: false,
                    class: "brushflow-editor__window"
                  }, {
                    default: _withCtx$4(() => [
                      _createVNode$4(_component_VWindowItem, { value: "base" }, {
                        default: _withCtx$4(() => [
                          _createElementVNode$4("section", _hoisted_1$4, [
                            _createElementVNode$4("header", _hoisted_2$4, [
                              _cache[59] || (_cache[59] = _createElementVNode$4("div", null, [
                                _createElementVNode$4("div", { class: "text-subtitle-1 font-weight-medium" }, "任务身份"),
                                _createElementVNode$4("div", { class: "text-body-2 text-medium-emphasis" }, "每个任务绑定一个站点和下载器")
                              ], -1)),
                              _createVNode$4(_component_VChip, {
                                size: "small",
                                color: "primary",
                                variant: "tonal"
                              }, {
                                default: _withCtx$4(() => [...(_cache[58] || (_cache[58] = [
                                  _createTextVNode$3("必填", -1)
                                ]))]),
                                _: 1
                              })
                            ]),
                            _createVNode$4(_component_VRow, null, {
                              default: _withCtx$4(() => [
                                _createVNode$4(_component_VCol, {
                                  cols: "12",
                                  md: "6"
                                }, {
                                  default: _withCtx$4(() => [
                                    _createVNode$4(_component_VTextField, {
                                      modelValue: localTask.value.name,
                                      "onUpdate:modelValue": _cache[1] || (_cache[1] = $event => ((localTask.value.name) = $event)),
                                      label: "任务名称",
                                      rules: [value => !!String(value || '').trim() || '请输入任务名称']
                                    }, null, 8, ["modelValue", "rules"])
                                  ]),
                                  _: 1
                                }),
                                _createVNode$4(_component_VCol, {
                                  cols: "12",
                                  md: "6"
                                }, {
                                  default: _withCtx$4(() => [
                                    _createVNode$4(_component_VSelect, {
                                      modelValue: localTask.value.site_id,
                                      "onUpdate:modelValue": _cache[2] || (_cache[2] = $event => ((localTask.value.site_id) = $event)),
                                      items: __props.sites,
                                      label: "站点",
                                      rules: [value => !!value || '请选择站点']
                                    }, null, 8, ["modelValue", "items", "rules"])
                                  ]),
                                  _: 1
                                }),
                                _createVNode$4(_component_VCol, {
                                  cols: "12",
                                  md: "6"
                                }, {
                                  default: _withCtx$4(() => [
                                    _createVNode$4(_component_VSelect, {
                                      modelValue: localTask.value.downloader,
                                      "onUpdate:modelValue": _cache[3] || (_cache[3] = $event => ((localTask.value.downloader) = $event)),
                                      items: __props.downloaders,
                                      label: "下载器",
                                      rules: [value => !!value || '请选择下载器']
                                    }, null, 8, ["modelValue", "items", "rules"])
                                  ]),
                                  _: 1
                                }),
                                _createVNode$4(_component_VCol, {
                                  cols: "12",
                                  md: "6"
                                }, {
                                  default: _withCtx$4(() => [
                                    _createVNode$4(_component_VTextField, {
                                      modelValue: localTask.value.save_path,
                                      "onUpdate:modelValue": _cache[4] || (_cache[4] = $event => ((localTask.value.save_path) = $event)),
                                      label: "保存目录",
                                      placeholder: "留空使用下载器默认目录"
                                    }, null, 8, ["modelValue"])
                                  ]),
                                  _: 1
                                })
                              ]),
                              _: 1
                            }),
                            _createElementVNode$4("div", _hoisted_3$3, [
                              _createVNode$4(_component_VSwitch, {
                                modelValue: localTask.value.enabled,
                                "onUpdate:modelValue": _cache[5] || (_cache[5] = $event => ((localTask.value.enabled) = $event)),
                                label: "启用任务",
                                color: "primary",
                                "hide-details": "",
                                inset: ""
                              }, null, 8, ["modelValue"]),
                              _createVNode$4(_component_VSwitch, {
                                modelValue: localTask.value.notify,
                                "onUpdate:modelValue": _cache[6] || (_cache[6] = $event => ((localTask.value.notify) = $event)),
                                label: "发送通知",
                                color: "primary",
                                "hide-details": "",
                                inset: ""
                              }, null, 8, ["modelValue"])
                            ])
                          ]),
                          _createElementVNode$4("section", _hoisted_4$3, [
                            _cache[60] || (_cache[60] = _createElementVNode$4("header", { class: "editor-section__head" }, [
                              _createElementVNode$4("div", null, [
                                _createElementVNode$4("div", { class: "text-subtitle-1 font-weight-medium" }, "刷新计划"),
                                _createElementVNode$4("div", { class: "text-body-2 text-medium-emphasis" }, "刷流刷新和下载状态检查分别调度")
                              ])
                            ], -1)),
                            _createVNode$4(_component_VRow, null, {
                              default: _withCtx$4(() => [
                                _createVNode$4(_component_VCol, {
                                  cols: "12",
                                  md: "6"
                                }, {
                                  default: _withCtx$4(() => [
                                    _createVNode$4(_component_VTextField, {
                                      modelValue: localTask.value.brush_interval,
                                      "onUpdate:modelValue": _cache[7] || (_cache[7] = $event => ((localTask.value.brush_interval) = $event)),
                                      modelModifiers: { number: true },
                                      type: "number",
                                      min: "1",
                                      max: "1440",
                                      label: "刷流刷新周期（分钟）"
                                    }, null, 8, ["modelValue"])
                                  ]),
                                  _: 1
                                }),
                                _createVNode$4(_component_VCol, {
                                  cols: "12",
                                  md: "6"
                                }, {
                                  default: _withCtx$4(() => [
                                    _createVNode$4(_component_VTextField, {
                                      modelValue: localTask.value.check_interval,
                                      "onUpdate:modelValue": _cache[8] || (_cache[8] = $event => ((localTask.value.check_interval) = $event)),
                                      modelModifiers: { number: true },
                                      type: "number",
                                      min: "1",
                                      max: "1440",
                                      label: "状态检查周期（分钟）"
                                    }, null, 8, ["modelValue"])
                                  ]),
                                  _: 1
                                }),
                                _createVNode$4(_component_VCol, {
                                  cols: "12",
                                  md: "6"
                                }, {
                                  default: _withCtx$4(() => [
                                    _createVNode$4(_component_VTextField, {
                                      modelValue: localTask.value.cron,
                                      "onUpdate:modelValue": _cache[9] || (_cache[9] = $event => ((localTask.value.cron) = $event)),
                                      label: "CRON 表达式",
                                      placeholder: "留空使用固定刷新周期"
                                    }, null, 8, ["modelValue"])
                                  ]),
                                  _: 1
                                }),
                                _createVNode$4(_component_VCol, {
                                  cols: "12",
                                  md: "6"
                                }, {
                                  default: _withCtx$4(() => [
                                    _createVNode$4(_component_VTextField, {
                                      modelValue: localTask.value.active_time_range,
                                      "onUpdate:modelValue": _cache[10] || (_cache[10] = $event => ((localTask.value.active_time_range) = $event)),
                                      label: "开启时间段",
                                      placeholder: "如 00:00-08:00"
                                    }, null, 8, ["modelValue"])
                                  ]),
                                  _: 1
                                })
                              ]),
                              _: 1
                            })
                          ]),
                          _createElementVNode$4("section", _hoisted_5$3, [
                            _cache[61] || (_cache[61] = _createElementVNode$4("header", { class: "editor-section__head" }, [
                              _createElementVNode$4("div", null, [
                                _createElementVNode$4("div", { class: "text-subtitle-1 font-weight-medium" }, "站点分享率控制"),
                                _createElementVNode$4("div", { class: "text-body-2 text-medium-emphasis" }, "根据最新站点统计自动等待或恢复刷流")
                              ])
                            ], -1)),
                            _createVNode$4(_component_VSwitch, {
                              modelValue: localTask.value.site_ratio_control,
                              "onUpdate:modelValue": _cache[11] || (_cache[11] = $event => ((localTask.value.site_ratio_control) = $event)),
                              label: "启用站点分享率控制",
                              color: "primary",
                              "hide-details": "",
                              inset: ""
                            }, null, 8, ["modelValue"]),
                            (localTask.value.site_ratio_control)
                              ? (_openBlock$4(), _createBlock$4(_component_VRow, { key: 0 }, {
                                  default: _withCtx$4(() => [
                                    _createVNode$4(_component_VCol, {
                                      cols: "12",
                                      md: "6"
                                    }, {
                                      default: _withCtx$4(() => [
                                        _createVNode$4(_component_VTextField, {
                                          modelValue: localTask.value.site_ratio_target,
                                          "onUpdate:modelValue": _cache[12] || (_cache[12] = $event => ((localTask.value.site_ratio_target) = $event)),
                                          modelModifiers: { number: true },
                                          type: "number",
                                          min: "0.01",
                                          step: "0.01",
                                          label: "目标分享率",
                                          rules: [value => Number(value) > 0 || '请输入大于 0 的目标分享率']
                                        }, null, 8, ["modelValue", "rules"])
                                      ]),
                                      _: 1
                                    })
                                  ]),
                                  _: 1
                                }))
                              : _createCommentVNode$4("", true)
                          ])
                        ]),
                        _: 1
                      }),
                      _createVNode$4(_component_VWindowItem, { value: "selection" }, {
                        default: _withCtx$4(() => [
                          _createElementVNode$4("section", _hoisted_6$3, [
                            _cache[62] || (_cache[62] = _createElementVNode$4("header", { class: "editor-section__head" }, [
                              _createElementVNode$4("div", null, [
                                _createElementVNode$4("div", { class: "text-subtitle-1 font-weight-medium" }, "来源与促销"),
                                _createElementVNode$4("div", { class: "text-body-2 text-medium-emphasis" }, "沿用站点列表页或 RSS 获取链路")
                              ])
                            ], -1)),
                            _createVNode$4(_component_VRow, null, {
                              default: _withCtx$4(() => [
                                _createVNode$4(_component_VCol, {
                                  cols: "12",
                                  md: "6"
                                }, {
                                  default: _withCtx$4(() => [
                                    _createVNode$4(_component_VSelect, {
                                      modelValue: localTask.value.freeleech,
                                      "onUpdate:modelValue": _cache[13] || (_cache[13] = $event => ((localTask.value.freeleech) = $event)),
                                      label: "促销",
                                      items: [
                        { title: '全部（包括普通）', value: '' },
                        { title: '免费', value: 'free' },
                        { title: '2X 免费', value: '2xfree' },
                      ]
                                    }, null, 8, ["modelValue"])
                                  ]),
                                  _: 1
                                }),
                                _createVNode$4(_component_VCol, {
                                  cols: "12",
                                  md: "6"
                                }, {
                                  default: _withCtx$4(() => [
                                    _createVNode$4(_component_VSelect, {
                                      modelValue: localTask.value.hr,
                                      "onUpdate:modelValue": _cache[14] || (_cache[14] = $event => ((localTask.value.hr) = $event)),
                                      label: "排除 H&R",
                                      items: [
                        { title: '是', value: 'yes' },
                        { title: '否', value: 'no' },
                      ]
                                    }, null, 8, ["modelValue"])
                                  ]),
                                  _: 1
                                })
                              ]),
                              _: 1
                            }),
                            _createElementVNode$4("div", _hoisted_7$3, [
                              _createVNode$4(_component_VSwitch, {
                                modelValue: localTask.value.rss_support,
                                "onUpdate:modelValue": _cache[15] || (_cache[15] = $event => ((localTask.value.rss_support) = $event)),
                                label: "使用 RSS",
                                color: "primary",
                                "hide-details": "",
                                inset: ""
                              }, null, 8, ["modelValue"]),
                              _createVNode$4(_component_VSwitch, {
                                modelValue: localTask.value.except_subscribe,
                                "onUpdate:modelValue": _cache[16] || (_cache[16] = $event => ((localTask.value.except_subscribe) = $event)),
                                label: "排除订阅",
                                color: "primary",
                                "hide-details": "",
                                inset: ""
                              }, null, 8, ["modelValue"])
                            ]),
                            _createVNode$4(_component_VSwitch, {
                              modelValue: localTask.value.demand_priority,
                              "onUpdate:modelValue": _cache[17] || (_cache[17] = $event => ((localTask.value.demand_priority) = $event)),
                              label: "优先选择下载需求高的种子",
                              color: "primary",
                              "hide-details": "",
                              inset: ""
                            }, null, 8, ["modelValue"]),
                            _cache[63] || (_cache[63] = _createElementVNode$4("div", { class: "text-body-2 text-medium-emphasis" }, " 下载和做种人数均大于零时，按「下载人数 ÷（做种人数 + 1）」从高到低选种。每 5 次新增中，第 5 次优先尝试新发布的种子。缺少有效人数时按发布时间排序，需要清理时仍优先选容量缺口小的种子。 ", -1))
                          ]),
                          _createElementVNode$4("section", _hoisted_8$3, [
                            _cache[64] || (_cache[64] = _createElementVNode$4("header", { class: "editor-section__head" }, [
                              _createElementVNode$4("div", null, [
                                _createElementVNode$4("div", { class: "text-subtitle-1 font-weight-medium" }, "下载器判重"),
                                _createElementVNode$4("div", { class: "text-body-2 text-medium-emphasis" }, "已存在的下载、暂停、做种和辅种任务都参与检查。")
                              ])
                            ], -1)),
                            _createElementVNode$4("div", _hoisted_9$3, [
                              _createVNode$4(_component_VSwitch, {
                                modelValue: localTask.value.dedupe_hash,
                                "onUpdate:modelValue": _cache[18] || (_cache[18] = $event => ((localTask.value.dedupe_hash) = $event)),
                                label: "跳过已有相同 Hash",
                                color: "primary",
                                "hide-details": "",
                                inset: ""
                              }, null, 8, ["modelValue"]),
                              _createVNode$4(_component_VSwitch, {
                                modelValue: localTask.value.dedupe_site_id,
                                "onUpdate:modelValue": _cache[19] || (_cache[19] = $event => ((localTask.value.dedupe_site_id) = $event)),
                                label: "跳过已有同站点种子 ID",
                                color: "primary",
                                "hide-details": "",
                                inset: ""
                              }, null, 8, ["modelValue"])
                            ]),
                            (localTask.value.dedupe_hash || (__props.globalSettings.global_on_demand_cleanup && localTask.value.proxy_delete))
                              ? (_openBlock$4(), _createBlock$4(_component_VSelect, {
                                  key: 0,
                                  modelValue: localTask.value.dedupe_downloaders,
                                  "onUpdate:modelValue": _cache[20] || (_cache[20] = $event => ((localTask.value.dedupe_downloaders) = $event)),
                                  items: __props.downloaders,
                                  class: "mt-4",
                                  label: "Hash 判重范围",
                                  multiple: "",
                                  chips: "",
                                  "closable-chips": "",
                                  clearable: "",
                                  "persistent-hint": "",
                                  hint: "留空只查任务下载器。选中其他下载器时也会检查任务下载器，查询失败时暂缓新增。"
                                }, null, 8, ["modelValue", "items"]))
                              : _createCommentVNode$4("", true),
                            _cache[65] || (_cache[65] = _createElementVNode$4("div", { class: "text-body-2 text-medium-emphasis mt-3" }, "站点 ID 仅检查任务下载器的备注详情链接。按需回收腾空间前始终检查 Hash。", -1))
                          ]),
                          _createElementVNode$4("section", _hoisted_10$3, [
                            _cache[66] || (_cache[66] = _createElementVNode$4("header", { class: "editor-section__head" }, [
                              _createElementVNode$4("div", null, [
                                _createElementVNode$4("div", { class: "text-subtitle-1 font-weight-medium" }, "候选过滤"),
                                _createElementVNode$4("div", { class: "text-body-2 text-medium-emphasis" }, "范围字段支持单值或“最小值-最大值”")
                              ])
                            ], -1)),
                            _createVNode$4(_component_VRow, null, {
                              default: _withCtx$4(() => [
                                _createVNode$4(_component_VCol, {
                                  cols: "12",
                                  md: "4"
                                }, {
                                  default: _withCtx$4(() => [
                                    _createVNode$4(_component_VTextField, {
                                      modelValue: localTask.value.size,
                                      "onUpdate:modelValue": _cache[21] || (_cache[21] = $event => ((localTask.value.size) = $event)),
                                      label: "种子大小（GiB）",
                                      placeholder: "10-80"
                                    }, null, 8, ["modelValue"])
                                  ]),
                                  _: 1
                                }),
                                _createVNode$4(_component_VCol, {
                                  cols: "12",
                                  md: "4"
                                }, {
                                  default: _withCtx$4(() => [
                                    _createVNode$4(_component_VTextField, {
                                      modelValue: localTask.value.seeder,
                                      "onUpdate:modelValue": _cache[22] || (_cache[22] = $event => ((localTask.value.seeder) = $event)),
                                      label: "做种人数",
                                      placeholder: "1-10"
                                    }, null, 8, ["modelValue"])
                                  ]),
                                  _: 1
                                }),
                                _createVNode$4(_component_VCol, {
                                  cols: "12",
                                  md: "4"
                                }, {
                                  default: _withCtx$4(() => [
                                    _createVNode$4(_component_VTextField, {
                                      modelValue: localTask.value.pubtime,
                                      "onUpdate:modelValue": _cache[23] || (_cache[23] = $event => ((localTask.value.pubtime) = $event)),
                                      label: "发布时间（分钟）",
                                      placeholder: "5-120"
                                    }, null, 8, ["modelValue"])
                                  ]),
                                  _: 1
                                }),
                                _createVNode$4(_component_VCol, {
                                  cols: "12",
                                  md: "4"
                                }, {
                                  default: _withCtx$4(() => [
                                    _createVNode$4(_component_VTextField, {
                                      modelValue: localTask.value.timezone_offset,
                                      "onUpdate:modelValue": _cache[24] || (_cache[24] = $event => ((localTask.value.timezone_offset) = $event)),
                                      modelModifiers: { number: true },
                                      type: "number",
                                      label: "站点时区偏移（小时）"
                                    }, null, 8, ["modelValue"])
                                  ]),
                                  _: 1
                                }),
                                _createVNode$4(_component_VCol, {
                                  cols: "12",
                                  md: "8"
                                }, {
                                  default: _withCtx$4(() => [
                                    _createVNode$4(_component_VTextField, {
                                      modelValue: localTask.value.include,
                                      "onUpdate:modelValue": _cache[25] || (_cache[25] = $event => ((localTask.value.include) = $event)),
                                      label: "包含规则",
                                      placeholder: "支持正则表达式"
                                    }, null, 8, ["modelValue"])
                                  ]),
                                  _: 1
                                }),
                                _createVNode$4(_component_VCol, { cols: "12" }, {
                                  default: _withCtx$4(() => [
                                    _createVNode$4(_component_VTextField, {
                                      modelValue: localTask.value.exclude,
                                      "onUpdate:modelValue": _cache[26] || (_cache[26] = $event => ((localTask.value.exclude) = $event)),
                                      label: "排除规则",
                                      placeholder: "支持正则表达式"
                                    }, null, 8, ["modelValue"])
                                  ]),
                                  _: 1
                                })
                              ]),
                              _: 1
                            })
                          ])
                        ]),
                        _: 1
                      }),
                      _createVNode$4(_component_VWindowItem, { value: "limits" }, {
                        default: _withCtx$4(() => [
                          _createElementVNode$4("section", _hoisted_11$3, [
                            _cache[67] || (_cache[67] = _createElementVNode$4("header", { class: "editor-section__head" }, [
                              _createElementVNode$4("div", null, [
                                _createElementVNode$4("div", { class: "text-subtitle-1 font-weight-medium" }, "新增任务上限"),
                                _createElementVNode$4("div", { class: "text-body-2 text-medium-emphasis" }, "达到任一上限后停止为当前任务新增种子")
                              ])
                            ], -1)),
                            _createVNode$4(_component_VRow, null, {
                              default: _withCtx$4(() => [
                                _createVNode$4(_component_VCol, {
                                  cols: "12",
                                  md: "6"
                                }, {
                                  default: _withCtx$4(() => [
                                    _createVNode$4(_component_VTextField, {
                                      modelValue: localTask.value.disksize,
                                      "onUpdate:modelValue": _cache[27] || (_cache[27] = $event => ((localTask.value.disksize) = $event)),
                                      modelModifiers: { number: true },
                                      type: "number",
                                      min: "0",
                                      label: "保种体积（GiB）"
                                    }, null, 8, ["modelValue"])
                                  ]),
                                  _: 1
                                }),
                                _createVNode$4(_component_VCol, {
                                  cols: "12",
                                  md: "6"
                                }, {
                                  default: _withCtx$4(() => [
                                    _createVNode$4(_component_VTextField, {
                                      modelValue: localTask.value.maxdlcount,
                                      "onUpdate:modelValue": _cache[28] || (_cache[28] = $event => ((localTask.value.maxdlcount) = $event)),
                                      modelModifiers: { number: true },
                                      type: "number",
                                      min: "0",
                                      label: "同时下载任务数"
                                    }, null, 8, ["modelValue"])
                                  ]),
                                  _: 1
                                }),
                                _createVNode$4(_component_VCol, {
                                  cols: "12",
                                  md: "6"
                                }, {
                                  default: _withCtx$4(() => [
                                    _createVNode$4(_component_VTextField, {
                                      modelValue: localTask.value.maxupspeed,
                                      "onUpdate:modelValue": _cache[29] || (_cache[29] = $event => ((localTask.value.maxupspeed) = $event)),
                                      modelModifiers: { number: true },
                                      type: "number",
                                      min: "0",
                                      label: "总上传带宽（KiB/s）"
                                    }, null, 8, ["modelValue"])
                                  ]),
                                  _: 1
                                }),
                                _createVNode$4(_component_VCol, {
                                  cols: "12",
                                  md: "6"
                                }, {
                                  default: _withCtx$4(() => [
                                    _createVNode$4(_component_VTextField, {
                                      modelValue: localTask.value.maxdlspeed,
                                      "onUpdate:modelValue": _cache[30] || (_cache[30] = $event => ((localTask.value.maxdlspeed) = $event)),
                                      modelModifiers: { number: true },
                                      type: "number",
                                      min: "0",
                                      label: "总下载带宽（KiB/s）"
                                    }, null, 8, ["modelValue"])
                                  ]),
                                  _: 1
                                })
                              ]),
                              _: 1
                            })
                          ]),
                          _createElementVNode$4("section", _hoisted_12$3, [
                            _cache[68] || (_cache[68] = _createElementVNode$4("header", { class: "editor-section__head" }, [
                              _createElementVNode$4("div", null, [
                                _createElementVNode$4("div", { class: "text-subtitle-1 font-weight-medium" }, "单种限速"),
                                _createElementVNode$4("div", { class: "text-body-2 text-medium-emphasis" }, "只作用于当前任务新添加的种子")
                              ])
                            ], -1)),
                            _createVNode$4(_component_VRow, null, {
                              default: _withCtx$4(() => [
                                _createVNode$4(_component_VCol, {
                                  cols: "12",
                                  md: "6"
                                }, {
                                  default: _withCtx$4(() => [
                                    _createVNode$4(_component_VTextField, {
                                      modelValue: localTask.value.up_speed,
                                      "onUpdate:modelValue": _cache[31] || (_cache[31] = $event => ((localTask.value.up_speed) = $event)),
                                      modelModifiers: { number: true },
                                      type: "number",
                                      min: "0",
                                      label: "上传限速（KiB/s）"
                                    }, null, 8, ["modelValue"])
                                  ]),
                                  _: 1
                                }),
                                _createVNode$4(_component_VCol, {
                                  cols: "12",
                                  md: "6"
                                }, {
                                  default: _withCtx$4(() => [
                                    _createVNode$4(_component_VTextField, {
                                      modelValue: localTask.value.dl_speed,
                                      "onUpdate:modelValue": _cache[32] || (_cache[32] = $event => ((localTask.value.dl_speed) = $event)),
                                      modelModifiers: { number: true },
                                      type: "number",
                                      min: "0",
                                      label: "下载限速（KiB/s）"
                                    }, null, 8, ["modelValue"])
                                  ]),
                                  _: 1
                                })
                              ]),
                              _: 1
                            })
                          ])
                        ]),
                        _: 1
                      }),
                      _createVNode$4(_component_VWindowItem, { value: "delete" }, {
                        default: _withCtx$4(() => [
                          _createElementVNode$4("section", _hoisted_13$3, [
                            _createElementVNode$4("header", _hoisted_14$3, [
                              _createElementVNode$4("div", null, [
                                _createElementVNode$4("div", _hoisted_15$3, _toDisplayString$4(__props.globalDynamicDelete ? '全局容量清理' : '删除模式'), 1),
                                _createElementVNode$4("div", _hoisted_16$3, _toDisplayString$4(__props.globalDynamicDelete ? '选择此任务是否参加全局容量清理' : '动态模式会在超过体积阈值后按现有算法托管删种'), 1)
                              ])
                            ]),
                            _createVNode$4(_component_VBtnToggle, {
                              class: "delete-mode-buttons",
                              modelValue: localTask.value.proxy_delete,
                              "onUpdate:modelValue": _cache[33] || (_cache[33] = $event => ((localTask.value.proxy_delete) = $event)),
                              mandatory: "",
                              color: "primary",
                              divided: ""
                            }, {
                              default: _withCtx$4(() => [
                                _createVNode$4(_component_VBtn, { value: false }, {
                                  default: _withCtx$4(() => [
                                    _createTextVNode$3(_toDisplayString$4(__props.globalDynamicDelete ? '不参与托管' : '按条件删除'), 1)
                                  ]),
                                  _: 1
                                }),
                                _createVNode$4(_component_VBtn, { value: true }, {
                                  default: _withCtx$4(() => [
                                    _createTextVNode$3(_toDisplayString$4(__props.globalDynamicDelete ? '参与全局托管' : '动态删种'), 1)
                                  ]),
                                  _: 1
                                })
                              ]),
                              _: 1
                            }, 8, ["modelValue"]),
                            _createElementVNode$4("div", _hoisted_17$3, [
                              _createElementVNode$4("div", _hoisted_18$3, [
                                _createElementVNode$4("span", _hoisted_19$3, "当前任务 · " + _toDisplayString$4(cleanupMode.value), 1),
                                _createVNode$4(_component_VBtn, {
                                  variant: "text",
                                  size: "small",
                                  color: "primary",
                                  onClick: _cache[34] || (_cache[34] = $event => (emit('open-global', 'capacity')))
                                }, {
                                  default: _withCtx$4(() => [...(_cache[69] || (_cache[69] = [
                                    _createTextVNode$3("容量清理设置", -1)
                                  ]))]),
                                  _: 1
                                })
                              ]),
                              (__props.globalDynamicDelete && localTask.value.proxy_delete)
                                ? (_openBlock$4(), _createElementBlock$4("div", _hoisted_20$3, [
                                    _createVNode$4(PolicyRules, { sections: effectiveRules.value }, null, 8, ["sections"]),
                                    _createElementVNode$4("p", _hoisted_21$3, "保护标签 · " + _toDisplayString$4(localTask.value.delete_except_tags || __props.globalSettings.global_delete_except_tags || '无额外标签'), 1)
                                  ]))
                                : _createCommentVNode$4("", true)
                            ]),
                            (localTask.value.proxy_delete && !__props.globalDynamicDelete)
                              ? (_openBlock$4(), _createBlock$4(_component_VRow, { key: 0 }, {
                                  default: _withCtx$4(() => [
                                    _createVNode$4(_component_VCol, { cols: "12" }, {
                                      default: _withCtx$4(() => [
                                        _createVNode$4(_component_VTextField, {
                                          modelValue: localTask.value.delete_size_range,
                                          "onUpdate:modelValue": _cache[35] || (_cache[35] = $event => ((localTask.value.delete_size_range) = $event)),
                                          label: "动态删种阈值（GiB）",
                                          placeholder: "如 350-500"
                                        }, null, 8, ["modelValue"])
                                      ]),
                                      _: 1
                                    })
                                  ]),
                                  _: 1
                                }))
                              : _createCommentVNode$4("", true)
                          ]),
                          _createElementVNode$4("section", _hoisted_22$3, [
                            (__props.globalDynamicDelete)
                              ? (_openBlock$4(), _createElementBlock$4("div", _hoisted_23$3, "以下条件留空继承全局，填写后仅覆盖当前任务。"))
                              : _createCommentVNode$4("", true),
                            _createVNode$4(_component_VTextField, {
                              modelValue: localTask.value.min_seed_hours,
                              "onUpdate:modelValue": _cache[36] || (_cache[36] = $event => ((localTask.value.min_seed_hours) = $event)),
                              modelModifiers: { number: true },
                              type: "number",
                              min: "0",
                              rules: [v => v == null || v === '' || (Number.isFinite(Number(v)) && Number(v) >= 0) || '请填写非负的小时数'],
                              clearable: "",
                              label: "累计做种目标（小时）",
                              hint: "留空继承全局。填 0 取消累计要求，排队主种仍受全局排队保留期保护。",
                              "persistent-hint": ""
                            }, null, 8, ["modelValue", "rules"])
                          ]),
                          _createElementVNode$4("section", _hoisted_24$3, [
                            _createElementVNode$4("header", _hoisted_25$3, [
                              _createElementVNode$4("div", null, [
                                _cache[70] || (_cache[70] = _createElementVNode$4("div", { class: "text-subtitle-1 font-weight-medium" }, "触发条件", -1)),
                                _createElementVNode$4("div", _hoisted_26$3, _toDisplayString$4(strict.value ? '回收文件必须达到闲置时长。分享率、上传量等其他条件不能单独触发回收。' : '满足任一条件可以进入初筛。'), 1)
                              ])
                            ]),
                            _createVNode$4(_component_VRow, null, {
                              default: _withCtx$4(() => [
                                (!__props.globalDynamicDelete)
                                  ? (_openBlock$4(), _createBlock$4(_component_VCol, {
                                      key: 0,
                                      cols: "12",
                                      md: "4"
                                    }, {
                                      default: _withCtx$4(() => [
                                        _createVNode$4(_component_VTextField, {
                                          modelValue: localTask.value.seed_time,
                                          "onUpdate:modelValue": _cache[37] || (_cache[37] = $event => ((localTask.value.seed_time) = $event)),
                                          modelModifiers: { number: true },
                                          type: "number",
                                          min: "0",
                                          clearable: "",
                                          hint: "留空继承全局，填写后覆盖",
                                          "persistent-hint": "",
                                          label: "做种时间（小时）"
                                        }, null, 8, ["modelValue"])
                                      ]),
                                      _: 1
                                    }))
                                  : _createCommentVNode$4("", true),
                                _createVNode$4(_component_VCol, {
                                  cols: "12",
                                  md: "4"
                                }, {
                                  default: _withCtx$4(() => [
                                    _createVNode$4(_component_VTextField, {
                                      modelValue: localTask.value.seed_ratio,
                                      "onUpdate:modelValue": _cache[38] || (_cache[38] = $event => ((localTask.value.seed_ratio) = $event)),
                                      modelModifiers: { number: true },
                                      type: "number",
                                      min: "0",
                                      clearable: "",
                                      hint: "留空继承全局，填写后覆盖",
                                      "persistent-hint": "",
                                      label: "分享率"
                                    }, null, 8, ["modelValue"])
                                  ]),
                                  _: 1
                                }),
                                _createVNode$4(_component_VCol, {
                                  cols: "12",
                                  md: "4"
                                }, {
                                  default: _withCtx$4(() => [
                                    _createVNode$4(_component_VTextField, {
                                      modelValue: localTask.value.seed_size,
                                      "onUpdate:modelValue": _cache[39] || (_cache[39] = $event => ((localTask.value.seed_size) = $event)),
                                      modelModifiers: { number: true },
                                      type: "number",
                                      min: "0",
                                      clearable: "",
                                      hint: "留空继承全局，填写后覆盖",
                                      "persistent-hint": "",
                                      label: "上传量（GiB）"
                                    }, null, 8, ["modelValue"])
                                  ]),
                                  _: 1
                                }),
                                _createVNode$4(_component_VCol, {
                                  cols: "12",
                                  md: "4"
                                }, {
                                  default: _withCtx$4(() => [
                                    _createVNode$4(_component_VTextField, {
                                      modelValue: localTask.value.download_time,
                                      "onUpdate:modelValue": _cache[40] || (_cache[40] = $event => ((localTask.value.download_time) = $event)),
                                      modelModifiers: { number: true },
                                      type: "number",
                                      min: "0",
                                      clearable: "",
                                      hint: "留空继承全局，填写后覆盖",
                                      "persistent-hint": "",
                                      label: "下载超时（小时）"
                                    }, null, 8, ["modelValue"])
                                  ]),
                                  _: 1
                                }),
                                _createVNode$4(_component_VCol, {
                                  cols: "12",
                                  md: "4"
                                }, {
                                  default: _withCtx$4(() => [
                                    _createVNode$4(_component_VTextField, {
                                      modelValue: localTask.value.seed_inactivetime,
                                      "onUpdate:modelValue": _cache[41] || (_cache[41] = $event => ((localTask.value.seed_inactivetime) = $event)),
                                      modelModifiers: { number: true },
                                      type: "number",
                                      min: "0",
                                      clearable: "",
                                      hint: "留空继承全局，回收文件时为最短闲置时间",
                                      "persistent-hint": "",
                                      label: "未活动时间（分钟）"
                                    }, null, 8, ["modelValue"])
                                  ]),
                                  _: 1
                                }),
                                _createVNode$4(_component_VCol, {
                                  cols: "12",
                                  md: "4"
                                }, {
                                  default: _withCtx$4(() => [
                                    _createVNode$4(_component_VTextField, {
                                      modelValue: localTask.value.seed_avgspeed,
                                      "onUpdate:modelValue": _cache[42] || (_cache[42] = $event => ((localTask.value.seed_avgspeed) = $event)),
                                      modelModifiers: { number: true },
                                      type: "number",
                                      min: "0",
                                      clearable: "",
                                      hint: "留空继承全局，填写后覆盖",
                                      "persistent-hint": "",
                                      label: "平均上传速度（KiB/s）"
                                    }, null, 8, ["modelValue"])
                                  ]),
                                  _: 1
                                }),
                                _createVNode$4(_component_VCol, {
                                  cols: "12",
                                  md: "8"
                                }, {
                                  default: _withCtx$4(() => [
                                    _createVNode$4(_sfc_main$5, {
                                      modelValue: localTask.value.delete_except_tags,
                                      "onUpdate:modelValue": _cache[43] || (_cache[43] = $event => ((localTask.value.delete_except_tags) = $event)),
                                      clearable: "",
                                      label: "删除排除标签（永久保护）",
                                      hint: "留空继承全局，回车添加，逗号或换行分隔，命中任一标签即保留",
                                      "persistent-hint": ""
                                    }, null, 8, ["modelValue"])
                                  ]),
                                  _: 1
                                })
                              ]),
                              _: 1
                            }),
                            _createVNode$4(_component_VSelect, {
                              modelValue: localTask.value.del_no_free,
                              "onUpdate:modelValue": _cache[44] || (_cache[44] = $event => ((localTask.value.del_no_free) = $event)),
                              items: [{ title: '继承全局', value: null }, { title: '启用', value: true }, { title: '关闭', value: false }],
                              label: "删除促销过期的未完成下载",
                              hint: "选择启用或关闭覆盖全局，继承全局使用全局开关",
                              "persistent-hint": ""
                            }, null, 8, ["modelValue"])
                          ])
                        ]),
                        _: 1
                      }),
                      _createVNode$4(_component_VWindowItem, { value: "advanced" }, {
                        default: _withCtx$4(() => [
                          _createElementVNode$4("section", _hoisted_27$3, [
                            _cache[72] || (_cache[72] = _createElementVNode$4("header", { class: "editor-section__head" }, [
                              _createElementVNode$4("div", null, [
                                _createElementVNode$4("div", { class: "text-subtitle-1 font-weight-medium" }, "下载器适配"),
                                _createElementVNode$4("div", { class: "text-body-2 text-medium-emphasis" }, "保留原有分类、提示跳过和自动归档能力")
                              ])
                            ], -1)),
                            _createVNode$4(_component_VRow, null, {
                              default: _withCtx$4(() => [
                                _createVNode$4(_component_VCol, {
                                  cols: "12",
                                  md: "6"
                                }, {
                                  default: _withCtx$4(() => [
                                    _createVNode$4(_component_VTextField, {
                                      modelValue: localTask.value.qb_category,
                                      "onUpdate:modelValue": _cache[45] || (_cache[45] = $event => ((localTask.value.qb_category) = $event)),
                                      label: "qBittorrent 分类"
                                    }, null, 8, ["modelValue"])
                                  ]),
                                  _: 1
                                }),
                                _createVNode$4(_component_VCol, {
                                  cols: "12",
                                  md: "6"
                                }, {
                                  default: _withCtx$4(() => [
                                    _createVNode$4(_component_VSwitch, {
                                      modelValue: localTask.value.allow_stall_pause,
                                      "onUpdate:modelValue": _cache[46] || (_cache[46] = $event => ((localTask.value.allow_stall_pause) = $event)),
                                      label: "允许本站停滞暂停与重试",
                                      hint: __props.globalSettings.global_stall_reclaim ? '已开启全局停滞回收。本站授权后，重试耗尽且符合保护规则的任务和独占文件会被删除。' : '还需在「全局设置 → 停滞重试」启用相应功能。',
                                      "persistent-hint": ""
                                    }, null, 8, ["modelValue", "hint"]),
                                    _createVNode$4(_component_VBtn, {
                                      variant: "text",
                                      size: "small",
                                      color: "primary",
                                      class: "mb-4",
                                      onClick: _cache[47] || (_cache[47] = $event => (emit('open-global', 'stall')))
                                    }, {
                                      default: _withCtx$4(() => [...(_cache[71] || (_cache[71] = [
                                        _createTextVNode$3("停滞重试设置", -1)
                                      ]))]),
                                      _: 1
                                    }),
                                    _createVNode$4(_component_VTextField, {
                                      modelValue: localTask.value.auto_archive_days,
                                      "onUpdate:modelValue": _cache[48] || (_cache[48] = $event => ((localTask.value.auto_archive_days) = $event)),
                                      modelModifiers: { number: true },
                                      type: "number",
                                      min: "0",
                                      label: "自动归档天数"
                                    }, null, 8, ["modelValue"])
                                  ]),
                                  _: 1
                                })
                              ]),
                              _: 1
                            }),
                            _createElementVNode$4("div", _hoisted_28$3, [
                              _createVNode$4(_component_VSwitch, {
                                modelValue: localTask.value.site_skip_tips,
                                "onUpdate:modelValue": _cache[49] || (_cache[49] = $event => ((localTask.value.site_skip_tips) = $event)),
                                label: "自动跳过下载提示",
                                color: "primary",
                                "hide-details": "",
                                inset: ""
                              }, null, 8, ["modelValue"])
                            ])
                          ])
                        ]),
                        _: 1
                      })
                    ]),
                    _: 1
                  }, 8, ["modelValue"]),
                  _createVNode$4(_component_VSheet, {
                    tag: "aside",
                    class: "brushflow-editor__summary"
                  }, {
                    default: _withCtx$4(() => [
                      _cache[82] || (_cache[82] = _createElementVNode$4("div", { class: "text-subtitle-1 font-weight-medium" }, "配置摘要", -1)),
                      _createElementVNode$4("dl", null, [
                        _createElementVNode$4("div", null, [
                          _cache[73] || (_cache[73] = _createElementVNode$4("dt", null, "站点", -1)),
                          _createElementVNode$4("dd", null, _toDisplayString$4(siteName.value), 1)
                        ]),
                        _createElementVNode$4("div", null, [
                          _cache[74] || (_cache[74] = _createElementVNode$4("dt", null, "下载器", -1)),
                          _createElementVNode$4("dd", null, _toDisplayString$4(localTask.value.downloader || '未选择'), 1)
                        ]),
                        _createElementVNode$4("div", null, [
                          _cache[75] || (_cache[75] = _createElementVNode$4("dt", null, "刷新", -1)),
                          _createElementVNode$4("dd", null, _toDisplayString$4(scheduleText.value), 1)
                        ]),
                        _createElementVNode$4("div", null, [
                          _cache[76] || (_cache[76] = _createElementVNode$4("dt", null, "检查", -1)),
                          _createElementVNode$4("dd", null, "每 " + _toDisplayString$4(localTask.value.check_interval || 5) + " 分钟", 1)
                        ]),
                        _createElementVNode$4("div", null, [
                          _cache[77] || (_cache[77] = _createElementVNode$4("dt", null, "时段", -1)),
                          _createElementVNode$4("dd", null, _toDisplayString$4(localTask.value.active_time_range || '全天'), 1)
                        ]),
                        _createElementVNode$4("div", null, [
                          _cache[78] || (_cache[78] = _createElementVNode$4("dt", null, "目标分享率", -1)),
                          _createElementVNode$4("dd", null, _toDisplayString$4(localTask.value.site_ratio_control ? localTask.value.site_ratio_target || '未设置' : '关闭'), 1)
                        ]),
                        _createElementVNode$4("div", null, [
                          _cache[79] || (_cache[79] = _createElementVNode$4("dt", null, "促销", -1)),
                          _createElementVNode$4("dd", null, _toDisplayString$4(localTask.value.freeleech === '2xfree' ? '2X 免费' : localTask.value.freeleech === 'free' ? '免费' : '全部'), 1)
                        ]),
                        _createElementVNode$4("div", null, [
                          _cache[80] || (_cache[80] = _createElementVNode$4("dt", null, "保种上限", -1)),
                          _createElementVNode$4("dd", null, _toDisplayString$4(localTask.value.disksize ? `${localTask.value.disksize} GiB` : '不限'), 1)
                        ]),
                        _createElementVNode$4("div", null, [
                          _cache[81] || (_cache[81] = _createElementVNode$4("dt", null, "清理方式", -1)),
                          _createElementVNode$4("dd", null, _toDisplayString$4(cleanupMode.value), 1)
                        ])
                      ])
                    ]),
                    _: 1
                  })
                ]),
                _: 1
              }, 512)
            ]),
            _: 1
          })
        ]),
        _: 1
      })
    ]),
    _: 1
  }, 8, ["model-value", "fullscreen"]))
}
}

};
const TaskEditorDialog = /*#__PURE__*/_export_sfc(_sfc_main$4, [['__scopeId',"data-v-1029479f"]]);

const {unref:_unref$2,createTextVNode:_createTextVNode$2,resolveComponent:_resolveComponent$3,withCtx:_withCtx$3,createVNode:_createVNode$3,createElementVNode:_createElementVNode$3,openBlock:_openBlock$3,createElementBlock:_createElementBlock$3,createCommentVNode:_createCommentVNode$3,toDisplayString:_toDisplayString$3,Fragment:_Fragment$2,renderList:_renderList$2,createBlock:_createBlock$3} = await importShared('vue');


const _hoisted_1$3 = { key: "general" };
const _hoisted_2$3 = { class: "flow-pair" };
const _hoisted_3$2 = { class: "flow-retention mt-3" };
const _hoisted_4$2 = { class: "flow-pair" };
const _hoisted_5$2 = { key: 0 };
const _hoisted_6$2 = { class: "flow-retention mt-3" };
const _hoisted_7$2 = {
  key: 0,
  class: "text-warning"
};
const _hoisted_8$2 = { key: 1 };
const _hoisted_9$2 = { key: 2 };
const _hoisted_10$2 = { key: "capacity" };
const _hoisted_11$2 = { class: "flow-inline" };
const _hoisted_12$2 = { key: 0 };
const _hoisted_13$2 = { class: "flow-pair mt-5" };
const _hoisted_14$2 = { class: "flow-inline mt-2" };
const _hoisted_15$2 = {
  key: 0,
  class: "text-warning"
};
const _hoisted_16$2 = { key: 0 };
const _hoisted_17$2 = { key: 1 };
const _hoisted_18$2 = { key: 2 };
const _hoisted_19$2 = { key: 3 };
const _hoisted_20$2 = { class: "flow-pair" };
const _hoisted_21$2 = {
  key: 4,
  class: "mt-3 text-warning"
};
const _hoisted_22$2 = { class: "flow-pair mt-5" };
const _hoisted_23$2 = {
  key: 0,
  class: "mt-3"
};
const _hoisted_24$2 = {
  key: 1,
  class: "flow-retention mt-3"
};
const _hoisted_25$2 = { class: "flow-inline" };
const _hoisted_26$2 = { key: 2 };
const _hoisted_27$2 = { key: 3 };
const _hoisted_28$2 = {
  key: 4,
  class: "text-warning"
};
const _hoisted_29$2 = ["open"];
const _hoisted_30$2 = { class: "flow-pair mt-4" };
const _hoisted_31$2 = {
  key: 0,
  class: "flow-retention mt-3"
};
const _hoisted_32$2 = {
  key: 2,
  class: "text-warning"
};
const _hoisted_33$2 = {
  key: 3,
  class: "text-warning"
};
const _hoisted_34$2 = {
  key: 4,
  class: "text-warning"
};
const _hoisted_35$2 = { key: "stall" };
const _hoisted_36$2 = { class: "flow-pair" };
const _hoisted_37$2 = { class: "flow-pair flow-switches" };
const _hoisted_38$2 = { class: "flow-pair mt-3" };
const _hoisted_39$1 = { class: "flow-inline mb-2" };
const _hoisted_40$1 = { key: 0 };
const _hoisted_41$1 = { key: 1 };

const {computed: computed$2,nextTick,ref: ref$2,watch: watch$2} = await importShared('vue');

const {useDisplay: useDisplay$1} = await importShared('vuetify');


const _sfc_main$3 = {
  __name: 'GlobalDeletePolicy',
  props: {
  modelValue: Boolean,
  draft: { type: Object, default: () => ({}) },
  initialTab: { type: String, default: 'general' },
  saveError: String,
  saving: Boolean,
},
  emits: ['update:modelValue', 'save'],
  setup(__props, { emit: __emit }) {

const props = __props;
const emit = __emit;
const { xs } = useDisplay$1();
const local = ref$2({});
const tab = ref$2('general');
const body = ref$2(null);
const low = ref$2(null);
const high = ref$2(null);
const tried = ref$2(false);
const canLink = computed$2(() => local.value.global_proxy_delete && strictCapacityMode(local.value));
const lowYieldActive = computed$2(() => lowYieldReclaimActive(local.value));
const canRetry = computed$2(() => canReclaimStalls(local.value));
const reclaimStalls = computed$2(() => canRetry.value && local.value.global_stall_reclaim);
const showRoots = computed$2(() => tab.value !== 'general' && (canLink.value || reclaimStalls.value));
const issue = computed$2(() => settingsIssue(local.value, low.value, high.value));
const ruleFields = [
  { key: 'global_seed_ratio', label: '分享率达到' },
  { key: 'global_seed_size', label: '累计上传量达到（GiB）' },
  { key: 'global_download_time', label: '下载超时（小时）' },
  { key: 'global_seed_avgspeed', label: '平均上传低于（KiB/s）' },
];
function setLink(enabled) {
  local.value.global_iyuu_reclaim = enabled;
  if (enabled && !local.value.global_inactive_hours) local.value.global_inactive_hours = 48;
}
watch$2(() => props.modelValue, open => {
  if (!open) return
  local.value = settingsFromStatus(props.draft);
  const values = String(local.value.global_delete_size_range || '').split('-').map(Number);
  low.value = values[0] || null;
  high.value = values[1] || null;
  tab.value = props.initialTab;
  tried.value = false;
});
watch$2(tab, async () => {
  await nextTick();
  body.value?.$el?.scrollTo(0, 0);
});
function save() {
  if (props.saving) return
  tried.value = true;
  if (issue.value) {
    tab.value = issue.value.tab;
    return
  }
  emit('save', {
    ...local.value,
    global_delete_size_range: local.value.global_proxy_delete ? [low.value, high.value].join('-') : null,
  });
}

return (_ctx, _cache) => {
  const _component_VToolbarTitle = _resolveComponent$3("VToolbarTitle");
  const _component_VBtn = _resolveComponent$3("VBtn");
  const _component_VToolbar = _resolveComponent$3("VToolbar");
  const _component_VTab = _resolveComponent$3("VTab");
  const _component_VTabs = _resolveComponent$3("VTabs");
  const _component_VDivider = _resolveComponent$3("VDivider");
  const _component_VSwitch = _resolveComponent$3("VSwitch");
  const _component_VTextField = _resolveComponent$3("VTextField");
  const _component_VSelect = _resolveComponent$3("VSelect");
  const _component_VCombobox = _resolveComponent$3("VCombobox");
  const _component_VCardText = _resolveComponent$3("VCardText");
  const _component_VAlert = _resolveComponent$3("VAlert");
  const _component_VSpacer = _resolveComponent$3("VSpacer");
  const _component_VCardActions = _resolveComponent$3("VCardActions");
  const _component_VCard = _resolveComponent$3("VCard");
  const _component_VDialog = _resolveComponent$3("VDialog");

  return (_openBlock$3(), _createBlock$3(_component_VDialog, {
    "model-value": __props.modelValue,
    fullscreen: _unref$2(xs),
    "max-width": "800",
    scrollable: "",
    persistent: __props.saving,
    "aria-label": "全局设置",
    "onUpdate:modelValue": _cache[41] || (_cache[41] = $event => (emit('update:modelValue', $event)))
  }, {
    default: _withCtx$3(() => [
      _createVNode$3(_component_VCard, { class: "flow-settings" }, {
        default: _withCtx$3(() => [
          _createVNode$3(_component_VToolbar, {
            color: "transparent",
            density: "comfortable"
          }, {
            default: _withCtx$3(() => [
              _createVNode$3(_component_VToolbarTitle, null, {
                default: _withCtx$3(() => [...(_cache[42] || (_cache[42] = [
                  _createTextVNode$2("全局设置", -1)
                ]))]),
                _: 1
              }),
              _createVNode$3(_component_VBtn, {
                icon: "mdi-close",
                variant: "text",
                "aria-label": "关闭全局设置",
                disabled: __props.saving,
                onClick: _cache[0] || (_cache[0] = $event => (emit('update:modelValue', false)))
              }, null, 8, ["disabled"])
            ]),
            _: 1
          }),
          _createVNode$3(_component_VTabs, {
            modelValue: tab.value,
            "onUpdate:modelValue": _cache[1] || (_cache[1] = $event => ((tab).value = $event)),
            color: "primary",
            grow: "",
            class: "flow-settings__tabs"
          }, {
            default: _withCtx$3(() => [
              _createVNode$3(_component_VTab, { value: "general" }, {
                default: _withCtx$3(() => [...(_cache[43] || (_cache[43] = [
                  _createTextVNode$2("常规", -1)
                ]))]),
                _: 1
              }),
              _createVNode$3(_component_VTab, { value: "capacity" }, {
                default: _withCtx$3(() => [...(_cache[44] || (_cache[44] = [
                  _createTextVNode$2("容量清理", -1)
                ]))]),
                _: 1
              }),
              _createVNode$3(_component_VTab, { value: "stall" }, {
                default: _withCtx$3(() => [...(_cache[45] || (_cache[45] = [
                  _createTextVNode$2("停滞重试", -1)
                ]))]),
                _: 1
              })
            ]),
            _: 1
          }, 8, ["modelValue"]),
          _createVNode$3(_component_VDivider),
          _createVNode$3(_component_VCardText, {
            ref_key: "body",
            ref: body,
            class: "flow-settings__body"
          }, {
            default: _withCtx$3(() => [
              (tab.value === 'general')
                ? (_openBlock$3(), _createElementBlock$3("section", _hoisted_1$3, [
                    _createElementVNode$3("div", _hoisted_2$3, [
                      _createVNode$3(_component_VSwitch, {
                        modelValue: local.value.enabled,
                        "onUpdate:modelValue": _cache[2] || (_cache[2] = $event => ((local.value.enabled) = $event)),
                        label: "启用站点刷流",
                        color: "primary",
                        "hide-details": "",
                        inset: ""
                      }, null, 8, ["modelValue"]),
                      _createVNode$3(_component_VSwitch, {
                        modelValue: local.value.show_sidebar_nav,
                        "onUpdate:modelValue": _cache[3] || (_cache[3] = $event => ((local.value.show_sidebar_nav) = $event)),
                        label: "显示侧栏入口",
                        color: "primary",
                        "hide-details": "",
                        inset: ""
                      }, null, 8, ["modelValue"])
                    ]),
                    _createVNode$3(_component_VDivider, { class: "my-4" }),
                    _cache[48] || (_cache[48] = _createElementVNode$3("h3", null, "容量清理与停滞回收", -1)),
                    _createElementVNode$3("div", _hoisted_3$2, [
                      _createVNode$3(_component_VTextField, {
                        modelValue: local.value.global_min_retention_hours,
                        "onUpdate:modelValue": _cache[4] || (_cache[4] = $event => ((local.value.global_min_retention_hours) = $event)),
                        modelModifiers: { number: true },
                        type: "number",
                        min: "0",
                        max: "87600",
                        step: "1",
                        label: "最低保留期（小时）",
                        hint: "默认 48 小时，填 0 关闭",
                        "persistent-hint": ""
                      }, null, 8, ["modelValue"]),
                      _cache[46] || (_cache[46] = _createElementVNode$3("p", null, "加入或完成任务时开始计时，取较晚的时间。主种独立计时。辅种默认也要满保留期，零流量辅种可单独设置观察期。未完成的任务从加入时算起。保留期内仍可暂停和重试。", -1))
                    ]),
                    _createVNode$3(_component_VDivider, { class: "my-4" }),
                    _cache[49] || (_cache[49] = _createElementVNode$3("h3", null, "新增任务限制", -1)),
                    _cache[50] || (_cache[50] = _createElementVNode$3("p", null, "所有站点共用。达到上限时暂缓添加，留空或填 0 表示不限。下载位包含正在排队下载的任务，和做种队列分开计算。", -1)),
                    _createElementVNode$3("div", _hoisted_4$2, [
                      _createVNode$3(_component_VTextField, {
                        modelValue: local.value.global_maxdlcount,
                        "onUpdate:modelValue": _cache[5] || (_cache[5] = $event => ((local.value.global_maxdlcount) = $event)),
                        modelModifiers: { number: true },
                        type: "number",
                        min: "0",
                        label: "同时下载任务数",
                        clearable: "",
                        "hide-details": "auto"
                      }, null, 8, ["modelValue"]),
                      _createVNode$3(_component_VTextField, {
                        modelValue: local.value.global_disksize,
                        "onUpdate:modelValue": _cache[6] || (_cache[6] = $event => ((local.value.global_disksize) = $event)),
                        modelModifiers: { number: true },
                        type: "number",
                        min: "0",
                        label: "刷流容量上限（GiB）",
                        clearable: "",
                        "hide-details": "auto"
                      }, null, 8, ["modelValue"]),
                      _createVNode$3(_component_VTextField, {
                        modelValue: local.value.global_maxupspeed,
                        "onUpdate:modelValue": _cache[7] || (_cache[7] = $event => ((local.value.global_maxupspeed) = $event)),
                        modelModifiers: { number: true },
                        type: "number",
                        min: "0",
                        label: "总上传带宽阈值（KiB/s）",
                        clearable: "",
                        "hide-details": "auto"
                      }, null, 8, ["modelValue"]),
                      _createVNode$3(_component_VTextField, {
                        modelValue: local.value.global_maxdlspeed,
                        "onUpdate:modelValue": _cache[8] || (_cache[8] = $event => ((local.value.global_maxdlspeed) = $event)),
                        modelModifiers: { number: true },
                        type: "number",
                        min: "0",
                        label: "总下载带宽阈值（KiB/s）",
                        clearable: "",
                        "hide-details": "auto"
                      }, null, 8, ["modelValue"])
                    ]),
                    _cache[51] || (_cache[51] = _createElementVNode$3("p", { class: "mt-4" }, "带宽阈值只决定是否新增任务。要给单个种子限速，请编辑相应站点的「运行限额」。", -1)),
                    (_unref$2(onDemandActive)(local.value))
                      ? (_openBlock$3(), _createElementBlock$3("p", _hoisted_5$2, "已开启按需清理。仅刷流容量不足时，会先检查能否安全腾出空间。"))
                      : _createCommentVNode$3("", true),
                    _createVNode$3(_component_VDivider, { class: "my-4" }),
                    _cache[52] || (_cache[52] = _createElementVNode$3("h3", null, "收益分析", -1)),
                    _createElementVNode$3("div", _hoisted_6$2, [
                      _createVNode$3(_component_VTextField, {
                        modelValue: local.value.global_low_yield_mib,
                        "onUpdate:modelValue": _cache[9] || (_cache[9] = $event => ((local.value.global_low_yield_mib) = $event)),
                        modelModifiers: { number: true },
                        type: "number",
                        min: "0",
                        max: "1024",
                        step: "1",
                        label: "小额上传阈值（MiB）",
                        hint: "填 0 关闭预览和例外回收",
                        "persistent-hint": ""
                      }, null, 8, ["modelValue"]),
                      _createElementVNode$3("div", null, [
                        (lowYieldActive.value)
                          ? (_openBlock$3(), _createElementBlock$3("p", _hoisted_7$2, "小额上传例外已开启。提高阈值会让更多任务和文件可能被提前永久删除。"))
                          : (local.value.global_low_yield_mib > 0)
                            ? (_openBlock$3(), _createElementBlock$3("p", _hoisted_8$2, "按主辅种近 24 小时合计上传量试算。当前仅预览，普通清理规则不变。"))
                            : (_openBlock$3(), _createElementBlock$3("p", _hoisted_9$2, "小额上传预览和例外回收已关闭。")),
                        _createVNode$3(_component_VBtn, {
                          variant: "text",
                          color: "primary",
                          size: "small",
                          onClick: _cache[10] || (_cache[10] = $event => (tab.value = 'capacity'))
                        }, {
                          default: _withCtx$3(() => [...(_cache[47] || (_cache[47] = [
                            _createTextVNode$2("设置容量清理", -1)
                          ]))]),
                          _: 1
                        })
                      ])
                    ])
                  ]))
                : (tab.value === 'capacity')
                  ? (_openBlock$3(), _createElementBlock$3("section", _hoisted_10$2, [
                      _createVNode$3(_component_VSwitch, {
                        modelValue: local.value.global_proxy_delete,
                        "onUpdate:modelValue": _cache[11] || (_cache[11] = $event => ((local.value.global_proxy_delete) = $event)),
                        label: "启用全局容量清理",
                        color: "primary",
                        inset: "",
                        "hide-details": ""
                      }, null, 8, ["modelValue"]),
                      _createElementVNode$3("div", _hoisted_11$2, [
                        _createElementVNode$3("span", null, "最低保留期 " + _toDisplayString$3(_unref$2(retentionLabel)(local.value.global_min_retention_hours)), 1),
                        _createVNode$3(_component_VBtn, {
                          variant: "text",
                          color: "primary",
                          size: "small",
                          onClick: _cache[12] || (_cache[12] = $event => (tab.value = 'general'))
                        }, {
                          default: _withCtx$3(() => [...(_cache[53] || (_cache[53] = [
                            _createTextVNode$2("调整保留期", -1)
                          ]))]),
                          _: 1
                        })
                      ]),
                      (!local.value.global_proxy_delete)
                        ? (_openBlock$3(), _createElementBlock$3("p", _hoisted_12$2, "容量清理已关闭。停滞重试按自己的设置运行。"))
                        : (_openBlock$3(), _createElementBlock$3(_Fragment$2, { key: 1 }, [
                            _createVNode$3(_component_VSelect, {
                              modelValue: local.value.global_cleanup_mode,
                              "onUpdate:modelValue": _cache[13] || (_cache[13] = $event => ((local.value.global_cleanup_mode) = $event)),
                              items: _unref$2(capacityModes),
                              label: "容量清理方式",
                              "hide-details": "",
                              class: "mt-3"
                            }, null, 8, ["modelValue", "items"]),
                            _createElementVNode$3("div", _hoisted_13$2, [
                              _createVNode$3(_component_VTextField, {
                                modelValue: high.value,
                                "onUpdate:modelValue": _cache[14] || (_cache[14] = $event => ((high).value = $event)),
                                modelModifiers: { number: true },
                                type: "number",
                                min: "0",
                                label: "开始清理容量（GiB）",
                                "hide-details": "auto"
                              }, null, 8, ["modelValue"]),
                              _createVNode$3(_component_VTextField, {
                                modelValue: low.value,
                                "onUpdate:modelValue": _cache[15] || (_cache[15] = $event => ((low).value = $event)),
                                modelModifiers: { number: true },
                                type: "number",
                                min: "0",
                                label: "停止清理容量（GiB）",
                                "hide-details": "auto"
                              }, null, 8, ["modelValue"])
                            ]),
                            _createElementVNode$3("div", _hoisted_14$2, [
                              _createElementVNode$3("span", null, "刷流容量上限 " + _toDisplayString$3(local.value.global_disksize ? local.value.global_disksize + ' GiB' : '不限'), 1),
                              _createVNode$3(_component_VBtn, {
                                variant: "text",
                                color: "primary",
                                size: "small",
                                onClick: _cache[16] || (_cache[16] = $event => (tab.value = 'general'))
                              }, {
                                default: _withCtx$3(() => [...(_cache[54] || (_cache[54] = [
                                  _createTextVNode$2("调整上限", -1)
                                ]))]),
                                _: 1
                              })
                            ]),
                            (local.value.global_disksize && Number(high.value) > Number(local.value.global_disksize))
                              ? (_openBlock$3(), _createElementBlock$3("p", _hoisted_15$2, " 开始清理容量高于新增上限，可能无法触发常规清理。 "))
                              : _createCommentVNode$3("", true),
                            (canLink.value)
                              ? (_openBlock$3(), _createElementBlock$3(_Fragment$2, { key: 1 }, [
                                  _createVNode$3(_component_VSwitch, {
                                    "model-value": _unref$2(onDemandActive)(local.value),
                                    disabled: !(local.value.global_disksize > 0),
                                    label: "容量不足时按需清理",
                                    color: "primary",
                                    inset: "",
                                    "hide-details": "",
                                    "onUpdate:modelValue": _cache[17] || (_cache[17] = $event => (local.value.global_on_demand_cleanup = $event))
                                  }, null, 8, ["model-value", "disabled"]),
                                  (!(local.value.global_disksize > 0))
                                    ? (_openBlock$3(), _createElementBlock$3("p", _hoisted_16$2, "请先设置刷流容量上限。"))
                                    : (_openBlock$3(), _createElementBlock$3("p", _hoisted_17$2, "新种子通过其他检查后，若仅受全局容量限制，可提前清理。按缺口整组回收，空间仍不够就不删。"))
                                ], 64))
                              : _createCommentVNode$3("", true),
                            _createVNode$3(_component_VDivider, { class: "my-4" }),
                            _createElementVNode$3("h3", null, _toDisplayString$3(canLink.value ? '回收文件的必要条件' : '清理候选条件'), 1),
                            (canLink.value)
                              ? (_openBlock$3(), _createElementBlock$3("p", _hoisted_18$2, "保留期和闲置时间都要满足。两轮确认已完成、无连接、无传输且考核放行，才会永久删除。"))
                              : (_openBlock$3(), _createElementBlock$3("p", _hoisted_19$2, "满足任一条件进入候选范围，仍需通过考核、标签与文件引用检查。全局条件留空时，仅按站点单独配置的条件筛选。")),
                            _createElementVNode$3("div", _hoisted_20$2, [
                              _createVNode$3(_component_VTextField, {
                                modelValue: local.value.global_min_seed_hours,
                                "onUpdate:modelValue": _cache[18] || (_cache[18] = $event => ((local.value.global_min_seed_hours) = $event)),
                                modelModifiers: { number: true },
                                type: "number",
                                min: "0",
                                clearable: "",
                                label: "累计做种（小时）",
                                hint: canLink.value ? '填 0 取消累计要求，留空由站点设置' : '',
                                "persistent-hint": canLink.value,
                                "hide-details": "auto"
                              }, null, 8, ["modelValue", "hint", "persistent-hint"]),
                              _createVNode$3(_component_VTextField, {
                                modelValue: local.value.global_inactive_hours,
                                "onUpdate:modelValue": _cache[19] || (_cache[19] = $event => ((local.value.global_inactive_hours) = $event)),
                                modelModifiers: { number: true },
                                type: "number",
                                min: "0",
                                clearable: "",
                                label: "连续闲置（小时）",
                                "hide-details": "auto"
                              }, null, 8, ["modelValue"])
                            ]),
                            (canLink.value && (local.value.global_min_seed_hours == null || local.value.global_min_seed_hours === '' || !(local.value.global_inactive_hours > 0)))
                              ? (_openBlock$3(), _createElementBlock$3("p", _hoisted_21$2, " 时长未设全的任务会保留。站点可在任务中单独设置。 "))
                              : _createCommentVNode$3("", true),
                            (canLink.value)
                              ? (_openBlock$3(), _createElementBlock$3(_Fragment$2, { key: 5 }, [
                                  _createElementVNode$3("div", _hoisted_22$2, [
                                    _createVNode$3(_component_VTextField, {
                                      modelValue: local.value.global_queued_retention_hours,
                                      "onUpdate:modelValue": _cache[20] || (_cache[20] = $event => ((local.value.global_queued_retention_hours) = $event)),
                                      modelModifiers: { number: true },
                                      min: "0",
                                      max: "87600",
                                      step: "1",
                                      type: "number",
                                      label: "排队主种保留期（小时）",
                                      hint: "仅累计做种填 0 时生效。从下载完成算起，填 0 始终保留排队主种。",
                                      "persistent-hint": ""
                                    }, null, 8, ["modelValue"]),
                                    _createVNode$3(_component_VTextField, {
                                      modelValue: local.value.global_stale_demand_hours,
                                      "onUpdate:modelValue": _cache[21] || (_cache[21] = $event => ((local.value.global_stale_demand_hours) = $event)),
                                      modelModifiers: { number: true },
                                      min: "0",
                                      max: "87600",
                                      step: "1",
                                      type: "number",
                                      label: "Tracker 观察期（小时）",
                                      hint: "填 0 只清理无人下载的任务。开启需至少 48 小时。",
                                      "persistent-hint": ""
                                    }, null, 8, ["modelValue"])
                                  ]),
                                  (local.value.global_stale_demand_hours >= 48)
                                    ? (_openBlock$3(), _createElementBlock$3("p", _hoisted_23$2, "按观察期内最高下载人数计时。单人观察 " + _toDisplayString$3(local.value.global_stale_demand_hours) + " 小时，多人至少 " + _toDisplayString$3(Math.max(168, local.value.global_stale_demand_hours)) + " 小时。上报正常且无活动满期后，可忽略下载人数。连接中或更新中暂停计时，发生传输或上报失败会重新观察。", 1))
                                    : _createCommentVNode$3("", true),
                                  (local.value.global_stale_demand_hours >= 48)
                                    ? (_openBlock$3(), _createElementBlock$3("div", _hoisted_24$2, [
                                        _createVNode$3(_component_VSelect, {
                                          modelValue: local.value.global_tracker_grace_hours,
                                          "onUpdate:modelValue": _cache[22] || (_cache[22] = $event => ((local.value.global_tracker_grace_hours) = $event)),
                                          items: [
                  { title: '不保留', value: 0 }, { title: '保留 1 小时', value: 1 }, { title: '保留 2 小时', value: 2 },
                ],
                                          label: "Tracker 人数归零后",
                                          "hide-details": ""
                                        }, null, 8, ["modelValue"]),
                                        _cache[55] || (_cache[55] = _createElementVNode$3("p", null, "下载人数短暂归零时，可保留已观察时长和最高人数。超过所选时长后重新观察。", -1))
                                      ]))
                                    : _createCommentVNode$3("", true),
                                  _createVNode$3(_component_VDivider, { class: "my-4" }),
                                  _createVNode$3(_component_VSwitch, {
                                    "model-value": lowYieldActive.value,
                                    disabled: !_unref$2(canReclaimLowYield)(local.value),
                                    label: "小额上传例外回收",
                                    color: "warning",
                                    inset: "",
                                    "hide-details": "",
                                    "onUpdate:modelValue": _cache[23] || (_cache[23] = $event => (local.value.global_low_yield_reclaim = $event))
                                  }, null, 8, ["model-value", "disabled"]),
                                  _createElementVNode$3("div", _hoisted_25$2, [
                                    _createElementVNode$3("span", null, "整组上传阈值 " + _toDisplayString$3(local.value.global_low_yield_mib > 0 ? local.value.global_low_yield_mib + ' MiB' : '已关闭'), 1),
                                    _createVNode$3(_component_VBtn, {
                                      variant: "text",
                                      color: "primary",
                                      size: "small",
                                      onClick: _cache[24] || (_cache[24] = $event => (tab.value = 'general'))
                                    }, {
                                      default: _withCtx$3(() => [...(_cache[56] || (_cache[56] = [
                                        _createTextVNode$2("调整上传阈值", -1)
                                      ]))]),
                                      _: 1
                                    })
                                  ]),
                                  (!_unref$2(canReclaimLowYield)(local.value))
                                    ? (_openBlock$3(), _createElementBlock$3("p", _hoisted_26$2, "启用需设置大于 0 的上传阈值，且全局连续闲置时间超过 6 小时。"))
                                    : (_openBlock$3(), _createElementBlock$3("p", _hoisted_27$2, "整组完整观察 24 小时，期间有上传但低于阈值、无下载，且 Tracker 上报正常、无人下载。零上传或站点单独设有闲置时间时仍按原规则处理。")),
                                  (lowYieldActive.value)
                                    ? (_openBlock$3(), _createElementBlock$3("p", _hoisted_28$2, "需要腾出空间时，闲置满 6 小时即可提前永久删除整组任务和文件。仍须满足最低保留期、H&R、文件引用和两轮无连接无传输检查。"))
                                    : _createCommentVNode$3("", true)
                                ], 64))
                              : _createCommentVNode$3("", true),
                            _createElementVNode$3("details", {
                              class: "mt-4",
                              open: !canLink.value
                            }, [
                              _createElementVNode$3("summary", null, _toDisplayString$3(canLink.value ? '仅预览和仅移除任务时使用的条件' : '其他候选条件'), 1),
                              _createElementVNode$3("div", _hoisted_30$2, [
                                (_openBlock$3(), _createElementBlock$3(_Fragment$2, null, _renderList$2(ruleFields, (field) => {
                                  return _createVNode$3(_component_VTextField, {
                                    key: field.key,
                                    modelValue: local.value[field.key],
                                    "onUpdate:modelValue": $event => ((local.value[field.key]) = $event),
                                    modelModifiers: { number: true },
                                    type: "number",
                                    min: "0",
                                    clearable: "",
                                    label: field.label,
                                    "hide-details": "auto"
                                  }, null, 8, ["modelValue", "onUpdate:modelValue", "label"])
                                }), 64))
                              ]),
                              _createVNode$3(_component_VSwitch, {
                                modelValue: local.value.global_del_no_free,
                                "onUpdate:modelValue": _cache[25] || (_cache[25] = $event => ((local.value.global_del_no_free) = $event)),
                                label: "免费期结束且下载未完成",
                                color: "primary",
                                inset: "",
                                "hide-details": ""
                              }, null, 8, ["modelValue"])
                            ], 8, _hoisted_29$2),
                            _createVNode$3(_sfc_main$5, {
                              modelValue: local.value.global_delete_except_tags,
                              "onUpdate:modelValue": _cache[26] || (_cache[26] = $event => ((local.value.global_delete_except_tags) = $event)),
                              label: "保护标签",
                              hint: "按回车添加。带任一标签的任务将保留，可在各站点覆盖。",
                              "persistent-hint": "",
                              class: "mt-4"
                            }, null, 8, ["modelValue"]),
                            (canLink.value)
                              ? (_openBlock$3(), _createElementBlock$3(_Fragment$2, { key: 6 }, [
                                  _createVNode$3(_component_VSwitch, {
                                    "model-value": local.value.global_iyuu_reclaim,
                                    label: "联动回收 IYUU 辅种",
                                    color: "primary",
                                    inset: "",
                                    "hide-details": "",
                                    class: "mt-3",
                                    "onUpdate:modelValue": setLink
                                  }, null, 8, ["model-value"]),
                                  _cache[58] || (_cache[58] = _createElementVNode$3("p", null, "只处理同一下载器内来源明确、文件清单完全一致的主种和辅种。组外仍有引用时整组保留。", -1)),
                                  (local.value.global_iyuu_reclaim)
                                    ? (_openBlock$3(), _createElementBlock$3("div", _hoisted_31$2, [
                                        _createVNode$3(_component_VTextField, {
                                          modelValue: local.value.global_iyuu_grace_hours,
                                          "onUpdate:modelValue": _cache[27] || (_cache[27] = $event => ((local.value.global_iyuu_grace_hours) = $event)),
                                          modelModifiers: { number: true },
                                          min: "0",
                                          max: "87600",
                                          step: "1",
                                          type: "number",
                                          label: "零流量辅种观察期（小时）",
                                          hint: "填 0 沿用普通保留期和闲置期",
                                          "persistent-hint": ""
                                        }, null, 8, ["modelValue"]),
                                        _cache[57] || (_cache[57] = _createElementVNode$3("p", null, "有 IYUU 成功记录和辅种标签，且从未下载或上传过数据的副本，单独计算观察期。主种计时不变。有过流量的任务仍须满足原保留期和闲置期。所有任务都要核对 Tracker 和个人考核。", -1))
                                      ]))
                                    : _createCommentVNode$3("", true),
                                  _cache[59] || (_cache[59] = _createElementVNode$3("p", null, "免考站点请在「H&R 助手 → 下载器任务」中设置。回收还需助手明确许可。", -1))
                                ], 64))
                              : _createCommentVNode$3("", true)
                          ], 64)),
                      (_unref$2(iyuuReclaimActive)(__props.draft) && !canLink.value)
                        ? (_openBlock$3(), _createElementBlock$3("p", _hoisted_32$2, "保存后将关闭 IYUU 联动，H&R 助手中的设置不变。"))
                        : _createCommentVNode$3("", true),
                      (_unref$2(lowYieldReclaimActive)(__props.draft) && !lowYieldActive.value)
                        ? (_openBlock$3(), _createElementBlock$3("p", _hoisted_33$2, "保存后将关闭小额上传例外回收。"))
                        : _createCommentVNode$3("", true),
                      (_unref$2(onDemandActive)(__props.draft) && (!canLink.value || !(local.value.global_disksize > 0)))
                        ? (_openBlock$3(), _createElementBlock$3("p", _hoisted_34$2, "保存后将关闭按需清理。"))
                        : _createCommentVNode$3("", true)
                    ]))
                  : (_openBlock$3(), _createElementBlock$3("section", _hoisted_35$2, [
                      _createVNode$3(_component_VSwitch, {
                        modelValue: local.value.global_stall_enabled,
                        "onUpdate:modelValue": _cache[28] || (_cache[28] = $event => ((local.value.global_stall_enabled) = $event)),
                        label: "检查下载停滞",
                        color: "primary",
                        inset: "",
                        "hide-details": ""
                      }, null, 8, ["modelValue"]),
                      _cache[61] || (_cache[61] = _createElementVNode$3("p", null, "仅处理未完成下载。还需在相应任务的「高级」中允许停滞暂停与重试。", -1)),
                      _createElementVNode$3("div", _hoisted_36$2, [
                        _createVNode$3(_component_VTextField, {
                          modelValue: local.value.global_stall_minutes,
                          "onUpdate:modelValue": _cache[29] || (_cache[29] = $event => ((local.value.global_stall_minutes) = $event)),
                          modelModifiers: { number: true },
                          type: "number",
                          min: "1",
                          max: "43200",
                          label: "无进度时长（分钟）",
                          "hide-details": "auto"
                        }, null, 8, ["modelValue"]),
                        _createVNode$3(_component_VTextField, {
                          modelValue: local.value.global_stall_after,
                          "onUpdate:modelValue": _cache[30] || (_cache[30] = $event => ((local.value.global_stall_after) = $event)),
                          label: "处理起始时间（留空不限）",
                          hint: "带时区，例如 2026-12-30T08:00:00+08:00",
                          "persistent-hint": ""
                        }, null, 8, ["modelValue"])
                      ]),
                      _createElementVNode$3("div", _hoisted_37$2, [
                        _createVNode$3(_component_VSwitch, {
                          modelValue: local.value.global_stall_notify,
                          "onUpdate:modelValue": _cache[31] || (_cache[31] = $event => ((local.value.global_stall_notify) = $event)),
                          disabled: !local.value.global_stall_enabled,
                          label: "异常变化时通知",
                          color: "primary",
                          inset: "",
                          "hide-details": ""
                        }, null, 8, ["modelValue", "disabled"]),
                        _createVNode$3(_component_VSwitch, {
                          modelValue: local.value.global_stall_pause,
                          "onUpdate:modelValue": _cache[32] || (_cache[32] = $event => ((local.value.global_stall_pause) = $event)),
                          disabled: !local.value.global_stall_enabled,
                          label: "允许暂停",
                          color: "primary",
                          inset: "",
                          "hide-details": ""
                        }, null, 8, ["modelValue", "disabled"]),
                        _createVNode$3(_component_VSwitch, {
                          modelValue: local.value.global_pause_expired,
                          "onUpdate:modelValue": _cache[33] || (_cache[33] = $event => ((local.value.global_pause_expired) = $event)),
                          disabled: !local.value.global_stall_enabled,
                          label: "免费结束时检查暂停",
                          color: "primary",
                          inset: "",
                          "hide-details": ""
                        }, null, 8, ["modelValue", "disabled"]),
                        _createVNode$3(_component_VSwitch, {
                          modelValue: local.value.global_stall_resume,
                          "onUpdate:modelValue": _cache[34] || (_cache[34] = $event => ((local.value.global_stall_resume) = $event)),
                          disabled: !local.value.global_stall_enabled,
                          label: "免费且有空位时重试",
                          color: "primary",
                          inset: "",
                          "hide-details": ""
                        }, null, 8, ["modelValue", "disabled"])
                      ]),
                      _createElementVNode$3("div", _hoisted_38$2, [
                        _createVNode$3(_component_VTextField, {
                          modelValue: local.value.global_retry_minutes,
                          "onUpdate:modelValue": _cache[35] || (_cache[35] = $event => ((local.value.global_retry_minutes) = $event)),
                          modelModifiers: { number: true },
                          type: "number",
                          min: "1",
                          max: "43200",
                          label: "重试间隔（分钟）",
                          "hide-details": "auto"
                        }, null, 8, ["modelValue"]),
                        _createVNode$3(_component_VTextField, {
                          modelValue: local.value.global_retry_limit,
                          "onUpdate:modelValue": _cache[36] || (_cache[36] = $event => ((local.value.global_retry_limit) = $event)),
                          modelModifiers: { number: true },
                          type: "number",
                          min: "0",
                          max: "20",
                          label: "最多重试次数",
                          "hide-details": "auto"
                        }, null, 8, ["modelValue"])
                      ]),
                      _cache[62] || (_cache[62] = _createElementVNode$3("p", { class: "mt-3" }, "移除「刷流停滞」标签可取消自动重试。", -1)),
                      _createVNode$3(_component_VDivider, { class: "my-4" }),
                      _createVNode$3(_component_VSwitch, {
                        "model-value": reclaimStalls.value,
                        disabled: !canRetry.value,
                        label: "重试耗尽后删除任务和独占文件",
                        color: "warning",
                        inset: "",
                        "hide-details": "",
                        "onUpdate:modelValue": _cache[37] || (_cache[37] = $event => (local.value.global_stall_reclaim = $event))
                      }, null, 8, ["model-value", "disabled"]),
                      _createElementVNode$3("div", _hoisted_39$1, [
                        _createElementVNode$3("span", null, "最低保留期 " + _toDisplayString$3(_unref$2(retentionLabel)(local.value.global_min_retention_hours)), 1),
                        _createVNode$3(_component_VBtn, {
                          variant: "text",
                          color: "primary",
                          size: "small",
                          onClick: _cache[38] || (_cache[38] = $event => (tab.value = 'general'))
                        }, {
                          default: _withCtx$3(() => [...(_cache[60] || (_cache[60] = [
                            _createTextVNode$2("调整保留期", -1)
                          ]))]),
                          _: 1
                        })
                      ]),
                      (!canRetry.value)
                        ? (_openBlock$3(), _createElementBlock$3("p", _hoisted_40$1, "请先开启检查、暂停和重试，重试次数至少为 1 次。保存当前设置将关闭停滞回收。"))
                        : _createCommentVNode$3("", true),
                      _cache[63] || (_cache[63] = _createElementVNode$3("p", null, "独立于容量清理，仅回收插件暂停且重试用尽仍无进度的任务。两轮确认考核放行、无其他引用才会永久删除。手动暂停或仅免费期结束时保留。", -1)),
                      (reclaimStalls.value)
                        ? (_openBlock$3(), _createElementBlock$3("p", _hoisted_41$1, "若在 H&R 助手中启用低下载量回收，助手核实无考核后可放行自己添加的全局 H&R 标签。要停用某站的例外，请在该站的删除排除标签中填入 H&R。"))
                        : _createCommentVNode$3("", true)
                    ])),
              (showRoots.value)
                ? (_openBlock$3(), _createElementBlock$3(_Fragment$2, { key: 3 }, [
                    _createVNode$3(_component_VDivider, { class: "my-4" }),
                    _cache[64] || (_cache[64] = _createElementVNode$3("h3", null, "文件回收范围", -1)),
                    _cache[65] || (_cache[65] = _createElementVNode$3("p", null, "容量清理与停滞回收共用此范围。仅填写 MoviePilot 容器内独立刷流目录的绝对路径。", -1)),
                    _createVNode$3(_component_VCombobox, {
                      modelValue: local.value.global_cleanup_roots,
                      "onUpdate:modelValue": _cache[39] || (_cache[39] = $event => ((local.value.global_cleanup_roots) = $event)),
                      multiple: "",
                      chips: "",
                      "closable-chips": "",
                      label: "允许回收的目录",
                      hint: "每个目录按回车确认",
                      "persistent-hint": "",
                      "error-messages": !_unref$2(validCleanupRoots)(local.value.global_cleanup_roots) ? '请填写有效的独立目录，不能使用根目录。' : ''
                    }, null, 8, ["modelValue", "error-messages"])
                  ], 64))
                : _createCommentVNode$3("", true)
            ]),
            _: 1
          }, 512),
          _createVNode$3(_component_VDivider),
          ((tried.value && issue.value) || __props.saveError)
            ? (_openBlock$3(), _createBlock$3(_component_VAlert, {
                key: 0,
                type: "error",
                density: "compact",
                variant: "tonal",
                class: "mx-4 mt-2"
              }, {
                default: _withCtx$3(() => [
                  _createTextVNode$2(_toDisplayString$3(tried.value && issue.value ? issue.value.message : __props.saveError), 1)
                ]),
                _: 1
              }))
            : _createCommentVNode$3("", true),
          _createVNode$3(_component_VCardActions, { class: "px-4" }, {
            default: _withCtx$3(() => [
              _createVNode$3(_component_VSpacer),
              _createVNode$3(_component_VBtn, {
                disabled: __props.saving,
                onClick: _cache[40] || (_cache[40] = $event => (emit('update:modelValue', false)))
              }, {
                default: _withCtx$3(() => [...(_cache[66] || (_cache[66] = [
                  _createTextVNode$2("取消", -1)
                ]))]),
                _: 1
              }, 8, ["disabled"]),
              _createVNode$3(_component_VBtn, {
                variant: "flat",
                color: "primary",
                loading: __props.saving,
                onClick: save
              }, {
                default: _withCtx$3(() => [...(_cache[67] || (_cache[67] = [
                  _createTextVNode$2("保存设置", -1)
                ]))]),
                _: 1
              }, 8, ["loading"])
            ]),
            _: 1
          })
        ]),
        _: 1
      })
    ]),
    _: 1
  }, 8, ["model-value", "fullscreen", "persistent"]))
}
}

};
const GlobalDeletePolicy = /*#__PURE__*/_export_sfc(_sfc_main$3, [['__scopeId',"data-v-19145b5d"]]);

const {toDisplayString:_toDisplayString$2,mergeProps:_mergeProps$1,createElementVNode:_createElementVNode$2,createVNode:_createVNode$2,resolveComponent:_resolveComponent$2,withCtx:_withCtx$2,openBlock:_openBlock$2,createBlock:_createBlock$2,createCommentVNode:_createCommentVNode$2,createElementBlock:_createElementBlock$2} = await importShared('vue');


const _hoisted_1$2 = {
  key: 1,
  class: "policy-text"
};
const _hoisted_2$2 = { class: "policy-text__full" };


const _sfc_main$2 = {
  __name: 'PolicyText',
  props: {
  short: { type: String, default: '' },
  full: { type: [String, Array], default: '' },
},
  setup(__props) {



return (_ctx, _cache) => {
  const _component_VSheet = _resolveComponent$2("VSheet");
  const _component_VMenu = _resolveComponent$2("VMenu");
  const _component_VTooltip = _resolveComponent$2("VTooltip");

  return (Array.isArray(__props.full))
    ? (_openBlock$2(), _createBlock$2(_component_VMenu, {
        key: 0,
        location: "top",
        "open-on-hover": "",
        "open-on-click": "",
        "close-on-content-click": false,
        "open-delay": 180,
        "close-delay": 160,
        offset: 8,
        width: "480",
        "max-width": "calc(100vw - 32px)"
      }, {
        activator: _withCtx$2(({ props }) => [
          _createElementVNode$2("button", _mergeProps$1(props, {
            type: "button",
            class: "policy-text__trigger"
          }), _toDisplayString$2(__props.short), 17)
        ]),
        default: _withCtx$2(() => [
          _createVNode$2(_component_VSheet, {
            class: "policy-text__panel",
            rounded: "lg",
            border: "",
            elevation: "6"
          }, {
            default: _withCtx$2(() => [
              _createVNode$2(PolicyRules, { sections: __props.full }, null, 8, ["sections"])
            ]),
            _: 1
          })
        ]),
        _: 1
      }))
    : (_openBlock$2(), _createElementBlock$2("span", _hoisted_1$2, [
        _createVNode$2(_component_VTooltip, {
          text: __props.full,
          location: "top",
          "max-width": "520"
        }, {
          activator: _withCtx$2(({ props }) => [
            _createElementVNode$2("span", _mergeProps$1(props, {
              class: "policy-text__short",
              tabindex: "0"
            }), _toDisplayString$2(__props.short), 17)
          ]),
          _: 1
        }, 8, ["text"]),
        _createElementVNode$2("span", _hoisted_2$2, _toDisplayString$2(__props.full), 1)
      ]))
}
}

};
const PolicyText = /*#__PURE__*/_export_sfc(_sfc_main$2, [['__scopeId',"data-v-0804dc48"]]);

/** 缺少跨度时不能把起始快照解读为零上传。 */
function sampleBytes(bytes) {
  if (!Number.isFinite(bytes) || bytes < 0) return '—'
  if (bytes === 0) return '0 B'
  const units = ['B', 'KiB', 'MiB', 'GiB', 'TiB', 'PiB'];
  const index = Math.min(units.length - 1, Math.max(0, Math.floor(Math.log2(bytes) / 10)));
  const value = bytes / 1024 ** index;
  if (value < 1) return '< 1 B'
  return Number(value.toFixed(index && value < 100 ? 2 : 0)) + ' ' + units[index]
}

function sampleDuration(data) {
  const hours = data?.hours;
  if (!Number.isFinite(hours) || hours <= 0) return '等待下一次采样'
  if (hours < 1) return Math.max(1, Math.round(hours * 60)) + ' 分钟'
  return Number(hours.toFixed(1)) + ' 小时'
}

function yieldRate(data) {
  return data?.complete && data.hours > 0 && Number.isFinite(data.per_gib) ? data.per_gib : null
}

/** 高低排名只比较完整样本。未采满的组仍可展开查看原始上传量。 */
function sortYieldGroups(groups, period, order, search) {
  const query = search.trim().toLowerCase();
  const visible = groups.filter(group =>
    (order !== 'preview' || group.low_candidate === true) &&
    (!query || [group.site, group.name, group.hash, ...(group.hashes || [])]
      .some(text => String(text || '').toLowerCase().includes(query))));
  return visible.sort((left, right) => {
    const a = yieldRate(left[period]);
    const b = yieldRate(right[period]);
    if (a == null || b == null) return Number(a == null) - Number(b == null)
    return order === 'high' ? b - a : a - b
  })
}

const {unref:_unref$1,createTextVNode:_createTextVNode$1,resolveComponent:_resolveComponent$1,withCtx:_withCtx$1,createVNode:_createVNode$1,openBlock:_openBlock$1,createBlock:_createBlock$1,createCommentVNode:_createCommentVNode$1,toDisplayString:_toDisplayString$1,createElementBlock:_createElementBlock$1,createElementVNode:_createElementVNode$1,normalizeStyle:_normalizeStyle$1,renderList:_renderList$1,Fragment:_Fragment$1} = await importShared('vue');


const _hoisted_1$1 = { key: 0 };
const _hoisted_2$1 = { class: "yield-row yield-note" };
const _hoisted_3$1 = { key: 0 };
const _hoisted_4$1 = {
  key: 0,
  class: "yield-summary",
  "aria-label": "实测流量"
};
const _hoisted_5$1 = { class: "yield-numbers" };
const _hoisted_6$1 = {
  key: 0,
  class: "yield-meter",
  "aria-hidden": "true"
};
const _hoisted_7$1 = { class: "yield-row" };
const _hoisted_8$1 = { class: "yield-key" };
const _hoisted_9$1 = { class: "yield-note" };
const _hoisted_10$1 = {
  key: 1,
  class: "yield-summary"
};
const _hoisted_11$1 = {
  key: 2,
  "aria-label": "站点流量"
};
const _hoisted_12$1 = {
  key: 0,
  class: "yield-note"
};
const _hoisted_13$1 = { class: "yield-note" };
const _hoisted_14$1 = {
  key: 1,
  class: "yield-more"
};
const _hoisted_15$1 = { class: "yield-note" };
const _hoisted_16$1 = {
  key: 2,
  class: "yield-more"
};
const _hoisted_17$1 = { class: "yield-note" };
const _hoisted_18$1 = { "aria-label": "当前文件组" };
const _hoisted_19$1 = { class: "yield-row" };
const _hoisted_20$1 = { class: "yield-note" };
const _hoisted_21$1 = {
  key: 0,
  class: "yield-note"
};
const _hoisted_22$1 = {
  key: 1,
  class: "mt-3"
};
const _hoisted_23$1 = {
  key: 0,
  class: "text-warning"
};
const _hoisted_24$1 = { key: 1 };
const _hoisted_25$1 = { class: "yield-note" };
const _hoisted_26$1 = { class: "yield-filters" };
const _hoisted_27$1 = {
  key: 0,
  class: "mt-3"
};
const _hoisted_28$1 = { class: "yield-row" };
const _hoisted_29$1 = { class: "yield-text" };
const _hoisted_30$1 = { class: "yield-note" };
const _hoisted_31$1 = {
  key: 0,
  class: "text-warning"
};
const _hoisted_32$1 = { class: "yield-rate" };
const _hoisted_33$1 = { class: "yield-details" };
const _hoisted_34$1 = { key: 0 };
const _hoisted_35$1 = { key: 1 };
const _hoisted_36$1 = { key: 2 };
const _hoisted_37$1 = { key: 3 };
const _hoisted_38$1 = {
  key: 3,
  class: "mt-2"
};

const {computed: computed$1,ref: ref$1,watch: watch$1} = await importShared('vue');

const {useDisplay} = await importShared('vuetify');


const _sfc_main$1 = {
  __name: 'YieldAnalysis',
  props: { modelValue: Boolean, api: Object, base: String },
  emits: ['update:modelValue'],
  setup(__props, { emit: __emit }) {

const props = __props;
const emit = __emit;
const { xs } = useDisplay();
const report = ref$1(null);
const loading = ref$1(false);
const error = ref$1('');
const period = ref$1('day');
const order = ref$1('low');
const search = ref$1('');
const summary = computed$1(() => report.value?.[period.value]);
const groups = computed$1(() => report.value?.groups || []);
const available = computed$1(() => groups.value.filter(group => yieldRate(group[period.value]) != null).length);
const orders = computed$1(() => {
  const options = [{ title: '每 GiB 上传从低到高', value: 'low' }, { title: '每 GiB 上传从高到低', value: 'high' }];
  if (period.value === 'day' && report.value?.low_yield_mib > 0) {
    const count = groups.value.filter(group => group.low_candidate).length;
    options.push({ title: '仅看小额上传试算（' + count + ' 组）', value: 'preview' });
  }
  return options
});
const visible = computed$1(() => sortYieldGroups(groups.value, period.value, order.value, search.value));
const mainShare = computed$1(() => {
  const { main_uploaded, aux_uploaded } = summary.value || {};
  const all = main_uploaded + aux_uploaded;
  return all > 0 && main_uploaded >= 0 && aux_uploaded >= 0 ? 100 * main_uploaded / all : null
});

let request = 0;
async function load() {
  const id = ++request;
  loading.value = true;
  error.value = '';
  try {
    const value = unwrapResponse(await props.api.get(props.base + '/yield'));
    if (id !== request) return
    if (!value || !value.day || !value.week) throw new Error('暂时没有可用的收益报告')
    report.value = value;
  } catch (err) {
    if (id === request) error.value = err?.message || '收益分析加载失败';
  } finally {
    if (id === request) loading.value = false;
  }
}

watch$1(() => [props.modelValue, props.base], ([open]) => {
  request++;
  report.value = null;
  if (!open) return
  period.value = 'day';
  order.value = 'low';
  search.value = '';
  load();
}, { immediate: true });
watch$1(orders, options => {
  if (!options.some(option => option.value === order.value)) order.value = 'low';
});

function volume(row, field) {
  return row?.hours > 0 ? sampleBytes(row[field]) : '—'
}

return (_ctx, _cache) => {
  const _component_VToolbarTitle = _resolveComponent$1("VToolbarTitle");
  const _component_VBtn = _resolveComponent$1("VBtn");
  const _component_VToolbar = _resolveComponent$1("VToolbar");
  const _component_VTab = _resolveComponent$1("VTab");
  const _component_VTabs = _resolveComponent$1("VTabs");
  const _component_VDivider = _resolveComponent$1("VDivider");
  const _component_VProgressLinear = _resolveComponent$1("VProgressLinear");
  const _component_VAlert = _resolveComponent$1("VAlert");
  const _component_VTextField = _resolveComponent$1("VTextField");
  const _component_VSelect = _resolveComponent$1("VSelect");
  const _component_VIcon = _resolveComponent$1("VIcon");
  const _component_VCardText = _resolveComponent$1("VCardText");
  const _component_VCard = _resolveComponent$1("VCard");
  const _component_VDialog = _resolveComponent$1("VDialog");

  return (_openBlock$1(), _createBlock$1(_component_VDialog, {
    "model-value": __props.modelValue,
    fullscreen: _unref$1(xs),
    scrollable: "",
    "max-width": "940",
    "aria-label": "收益分析",
    "onUpdate:modelValue": _cache[4] || (_cache[4] = $event => (emit('update:modelValue', $event)))
  }, {
    default: _withCtx$1(() => [
      _createVNode$1(_component_VCard, { class: "yield-view" }, {
        default: _withCtx$1(() => [
          _createVNode$1(_component_VToolbar, {
            color: "transparent",
            density: "comfortable"
          }, {
            default: _withCtx$1(() => [
              _createVNode$1(_component_VToolbarTitle, null, {
                default: _withCtx$1(() => [...(_cache[5] || (_cache[5] = [
                  _createTextVNode$1("收益分析", -1)
                ]))]),
                _: 1
              }),
              _createVNode$1(_component_VBtn, {
                icon: "mdi-refresh",
                variant: "text",
                "aria-label": "刷新收益分析",
                loading: loading.value,
                onClick: load
              }, null, 8, ["loading"]),
              _createVNode$1(_component_VBtn, {
                icon: "mdi-close",
                variant: "text",
                "aria-label": "关闭收益分析",
                onClick: _cache[0] || (_cache[0] = $event => (emit('update:modelValue', false)))
              })
            ]),
            _: 1
          }),
          _createVNode$1(_component_VTabs, {
            modelValue: period.value,
            "onUpdate:modelValue": _cache[1] || (_cache[1] = $event => ((period).value = $event)),
            color: "primary",
            grow: _unref$1(xs)
          }, {
            default: _withCtx$1(() => [
              _createVNode$1(_component_VTab, { value: "day" }, {
                default: _withCtx$1(() => [...(_cache[6] || (_cache[6] = [
                  _createTextVNode$1("近 24 小时", -1)
                ]))]),
                _: 1
              }),
              _createVNode$1(_component_VTab, { value: "week" }, {
                default: _withCtx$1(() => [...(_cache[7] || (_cache[7] = [
                  _createTextVNode$1("近 7 天", -1)
                ]))]),
                _: 1
              })
            ]),
            _: 1
          }, 8, ["modelValue", "grow"]),
          _createVNode$1(_component_VDivider),
          _createVNode$1(_component_VCardText, { class: "yield-body" }, {
            default: _withCtx$1(() => [
              (loading.value)
                ? (_openBlock$1(), _createBlock$1(_component_VProgressLinear, {
                    key: 0,
                    indeterminate: "",
                    color: "primary",
                    "aria-label": "正在读取收益"
                  }))
                : _createCommentVNode$1("", true),
              (error.value)
                ? (_openBlock$1(), _createBlock$1(_component_VAlert, {
                    key: 1,
                    type: "error",
                    variant: "tonal",
                    density: "compact"
                  }, {
                    default: _withCtx$1(() => [
                      _createTextVNode$1(_toDisplayString$1(error.value), 1),
                      (report.value)
                        ? (_openBlock$1(), _createElementBlock$1("span", _hoisted_1$1, "，仍显示上次数据。"))
                        : _createCommentVNode$1("", true),
                      _createVNode$1(_component_VBtn, {
                        variant: "text",
                        size: "small",
                        disabled: loading.value,
                        onClick: load
                      }, {
                        default: _withCtx$1(() => [...(_cache[8] || (_cache[8] = [
                          _createTextVNode$1("重试", -1)
                        ]))]),
                        _: 1
                      }, 8, ["disabled"])
                    ]),
                    _: 1
                  }))
                : _createCommentVNode$1("", true),
              (report.value)
                ? (_openBlock$1(), _createElementBlock$1(_Fragment$1, { key: 2 }, [
                    _createElementVNode$1("div", _hoisted_2$1, [
                      _cache[9] || (_cache[9] = _createElementVNode$1("span", null, "下载器实测流量，站点结算以个人记录为准。", -1)),
                      (report.value.sampled_at)
                        ? (_openBlock$1(), _createElementBlock$1("span", _hoisted_3$1, "采样于 " + _toDisplayString$1(_unref$1(formatDateTime)(report.value.sampled_at * 1000)), 1))
                        : _createCommentVNode$1("", true)
                    ]),
                    (summary.value?.hours > 0)
                      ? (_openBlock$1(), _createElementBlock$1("section", _hoisted_4$1, [
                          _createElementVNode$1("dl", _hoisted_5$1, [
                            _createElementVNode$1("div", null, [
                              _cache[10] || (_cache[10] = _createElementVNode$1("dt", null, "上传", -1)),
                              _createElementVNode$1("dd", null, _toDisplayString$1(_unref$1(sampleBytes)(summary.value.uploaded)), 1)
                            ]),
                            _createElementVNode$1("div", null, [
                              _cache[11] || (_cache[11] = _createElementVNode$1("dt", null, "下载", -1)),
                              _createElementVNode$1("dd", null, _toDisplayString$1(_unref$1(sampleBytes)(summary.value.downloaded)), 1)
                            ]),
                            _createElementVNode$1("div", null, [
                              _cache[12] || (_cache[12] = _createElementVNode$1("dt", null, "每占用 1 GiB 的上传量", -1)),
                              _createElementVNode$1("dd", null, _toDisplayString$1(_unref$1(sampleBytes)(_unref$1(yieldRate)(summary.value))), 1)
                            ])
                          ]),
                          (mainShare.value != null)
                            ? (_openBlock$1(), _createElementBlock$1("div", _hoisted_6$1, [
                                _createElementVNode$1("div", {
                                  style: _normalizeStyle$1({ width: mainShare.value + '%' })
                                }, null, 4)
                              ]))
                            : _createCommentVNode$1("", true),
                          _createElementVNode$1("div", _hoisted_7$1, [
                            _createElementVNode$1("div", _hoisted_8$1, [
                              _createElementVNode$1("span", null, "主种 " + _toDisplayString$1(_unref$1(sampleBytes)(summary.value.main_uploaded)), 1),
                              _createElementVNode$1("span", null, "辅种 " + _toDisplayString$1(_unref$1(sampleBytes)(summary.value.aux_uploaded)), 1)
                            ]),
                            _createElementVNode$1("span", _hoisted_9$1, "已观察 " + _toDisplayString$1(_unref$1(sampleDuration)(summary.value)) + _toDisplayString$1(summary.value.complete ? '' : ' · 样本未满'), 1)
                          ])
                        ]))
                      : (_openBlock$1(), _createElementBlock$1("div", _hoisted_10$1, [
                          _createElementVNode$1("h3", null, _toDisplayString$1(report.value.sampled_at ? '等待下一次采样' : '等待首次采样'), 1),
                          _cache[13] || (_cache[13] = _createElementVNode$1("p", null, "需要两次有效采样才能计算流量。刷新只读取已有记录。", -1))
                        ])),
                    (report.value.sites?.length || report.value.candidates?.length)
                      ? (_openBlock$1(), _createElementBlock$1("section", _hoisted_11$1, [
                          _cache[17] || (_cache[17] = _createElementVNode$1("h3", null, "站点流量", -1)),
                          _cache[18] || (_cache[18] = _createElementVNode$1("div", { class: "yield-note" }, "按主种所属站点汇总，计入关联辅种和退出前已采集的流量。", -1)),
                          (report.value.main_count > groups.value.length)
                            ? (_openBlock$1(), _createElementBlock$1("div", _hoisted_12$1, " 已核对 " + _toDisplayString$1(groups.value.length) + " / " + _toDisplayString$1(report.value.main_count) + " 个刷流主种。部分共享文件或归属不明的任务不计入排名。 ", 1))
                            : _createCommentVNode$1("", true),
                          (_openBlock$1(true), _createElementBlock$1(_Fragment$1, null, _renderList$1(report.value.sites, (site) => {
                            return (_openBlock$1(), _createElementBlock$1("div", {
                              key: site.site,
                              class: "yield-site"
                            }, [
                              _createElementVNode$1("strong", null, _toDisplayString$1(site.site), 1),
                              _createElementVNode$1("span", null, "上传 " + _toDisplayString$1(volume(site[period.value], 'uploaded')), 1),
                              _createElementVNode$1("span", null, "其中辅种 " + _toDisplayString$1(volume(site[period.value], 'aux_uploaded')), 1),
                              _createElementVNode$1("span", null, "下载 " + _toDisplayString$1(volume(site[period.value], 'downloaded')), 1),
                              _createElementVNode$1("span", _hoisted_13$1, _toDisplayString$1(_unref$1(sampleDuration)(site[period.value])), 1)
                            ]))
                          }), 128)),
                          (report.value.candidates?.length)
                            ? (_openBlock$1(), _createElementBlock$1("details", _hoisted_14$1, [
                                _cache[14] || (_cache[14] = _createElementVNode$1("summary", null, "候选人数覆盖情况", -1)),
                                _cache[15] || (_cache[15] = _createElementVNode$1("p", { class: "yield-note" }, "下载和做种人数均大于零才计为有效。开启需求优先后，每新增 5 个任务仍有 1 次优先尝试最新发布的种子。", -1)),
                                (_openBlock$1(true), _createElementBlock$1(_Fragment$1, null, _renderList$1(report.value.candidates, (item) => {
                                  return (_openBlock$1(), _createElementBlock$1("div", {
                                    key: item.site,
                                    class: "yield-row mt-2"
                                  }, [
                                    _createElementVNode$1("strong", null, _toDisplayString$1(item.site) + " · 有效 " + _toDisplayString$1(item.usable) + "/" + _toDisplayString$1(item.total), 1),
                                    _createElementVNode$1("span", null, "有人下载 " + _toDisplayString$1(item.peers_positive) + " · 有人做种 " + _toDisplayString$1(item.seeders_positive), 1),
                                    _createElementVNode$1("span", _hoisted_15$1, _toDisplayString$1(item.enabled ? '需求优先' : '最新优先') + " · " + _toDisplayString$1(_unref$1(formatDateTime)(item.at)), 1)
                                  ]))
                                }), 128))
                              ]))
                            : _createCommentVNode$1("", true),
                          (period.value === 'week' && report.value.days?.length)
                            ? (_openBlock$1(), _createElementBlock$1("details", _hoisted_16$1, [
                                _cache[16] || (_cache[16] = _createElementVNode$1("summary", null, "按自然日查看", -1)),
                                (_openBlock$1(true), _createElementBlock$1(_Fragment$1, null, _renderList$1(report.value.days, (day) => {
                                  return (_openBlock$1(), _createElementBlock$1("div", {
                                    key: day.date,
                                    class: "yield-site"
                                  }, [
                                    _createElementVNode$1("strong", null, _toDisplayString$1(day.date), 1),
                                    _createElementVNode$1("span", null, "上传 " + _toDisplayString$1(volume(day, 'uploaded')), 1),
                                    _createElementVNode$1("span", null, "其中辅种 " + _toDisplayString$1(volume(day, 'aux_uploaded')), 1),
                                    _createElementVNode$1("span", null, "下载 " + _toDisplayString$1(volume(day, 'downloaded')), 1),
                                    _createElementVNode$1("span", _hoisted_17$1, _toDisplayString$1(day.hours > 0 ? _unref$1(sampleDuration)(day) : '无样本'), 1)
                                  ]))
                                }), 128))
                              ]))
                            : _createCommentVNode$1("", true)
                        ]))
                      : _createCommentVNode$1("", true),
                    _createElementVNode$1("section", _hoisted_18$1, [
                      _createElementVNode$1("div", _hoisted_19$1, [
                        _cache[19] || (_cache[19] = _createElementVNode$1("h3", null, "当前文件组", -1)),
                        _createElementVNode$1("span", _hoisted_20$1, "样本完整 " + _toDisplayString$1(available.value) + " / " + _toDisplayString$1(groups.value.length) + " 组", 1)
                      ]),
                      _cache[27] || (_cache[27] = _createElementVNode$1("p", { class: "yield-note" }, "按每 GiB 占用产生的上传量排名，同一文件只计一次空间。样本不足的组列在末尾。", -1)),
                      (report.value.tracker_grace_hours > 0)
                        ? (_openBlock$1(), _createElementBlock$1("p", _hoisted_21$1, "Tracker 下载人数归零后，原有进度最多保留 " + _toDisplayString$1(report.value.tracker_grace_hours) + " 小时。", 1))
                        : _createCommentVNode$1("", true),
                      (period.value === 'day' && report.value.low_yield_mib > 0)
                        ? (_openBlock$1(), _createElementBlock$1("div", _hoisted_22$1, [
                            (report.value.low_yield_reclaim === true)
                              ? (_openBlock$1(), _createElementBlock$1("strong", _hoisted_23$1, "小额上传例外已开启 · 容量清理可提前永久删除任务和文件"))
                              : (_openBlock$1(), _createElementBlock$1("strong", _hoisted_24$1, "小额上传仅预览 · 普通清理规则不变")),
                            _createElementVNode$1("p", _hoisted_25$1, "整组近 24 小时有上传但不足 " + _toDisplayString$1(report.value.low_yield_mib) + " MiB、无下载，已过保留期且闲置满 6 小时。零上传和站点自定闲置时间的任务按原规则处理。", 1),
                            _cache[20] || (_cache[20] = _createElementVNode$1("p", { class: "yield-note" }, "试算结果仅供参考。实际回收须上报正常、无人下载，并通过 H&R、文件引用及两轮无连接无传输检查。", -1))
                          ]))
                        : _createCommentVNode$1("", true),
                      (groups.value.length)
                        ? (_openBlock$1(), _createElementBlock$1(_Fragment$1, { key: 2 }, [
                            _createElementVNode$1("div", _hoisted_26$1, [
                              _createVNode$1(_component_VTextField, {
                                modelValue: search.value,
                                "onUpdate:modelValue": _cache[2] || (_cache[2] = $event => ((search).value = $event)),
                                label: "搜索站点、名称或哈希",
                                type: "search",
                                "prepend-inner-icon": "mdi-magnify",
                                density: "compact",
                                "hide-details": ""
                              }, null, 8, ["modelValue"]),
                              _createVNode$1(_component_VSelect, {
                                modelValue: order.value,
                                "onUpdate:modelValue": _cache[3] || (_cache[3] = $event => ((order).value = $event)),
                                label: "查看顺序",
                                items: orders.value,
                                density: "compact",
                                "hide-details": ""
                              }, null, 8, ["modelValue", "items"])
                            ]),
                            (!visible.value.length)
                              ? (_openBlock$1(), _createElementBlock$1("p", _hoisted_27$1, "没有符合当前条件的文件组。"))
                              : _createCommentVNode$1("", true),
                            (_openBlock$1(true), _createElementBlock$1(_Fragment$1, null, _renderList$1(visible.value, (group) => {
                              return (_openBlock$1(), _createElementBlock$1("details", {
                                key: group.hash,
                                class: "yield-group"
                              }, [
                                _createElementVNode$1("summary", null, [
                                  _createElementVNode$1("div", _hoisted_28$1, [
                                    _createElementVNode$1("div", _hoisted_29$1, [
                                      _createElementVNode$1("strong", null, _toDisplayString$1(group.name || group.hash), 1),
                                      _createElementVNode$1("div", _hoisted_30$1, [
                                        _createTextVNode$1(_toDisplayString$1(group.site) + " · " + _toDisplayString$1(_unref$1(sampleBytes)(group.size)) + " · 上传 " + _toDisplayString$1(volume(group[period.value], 'uploaded')) + " ", 1),
                                        (group.low_candidate && period.value === 'day')
                                          ? (_openBlock$1(), _createElementBlock$1("span", _hoisted_31$1, " · 小额上传试算命中"))
                                          : _createCommentVNode$1("", true)
                                      ])
                                    ]),
                                    _createElementVNode$1("span", _hoisted_32$1, [
                                      (_unref$1(yieldRate)(group[period.value]) != null)
                                        ? (_openBlock$1(), _createElementBlock$1(_Fragment$1, { key: 0 }, [
                                            _createTextVNode$1(_toDisplayString$1(_unref$1(sampleBytes)(group[period.value].per_gib)) + " / GiB", 1)
                                          ], 64))
                                        : (_openBlock$1(), _createElementBlock$1(_Fragment$1, { key: 1 }, [
                                            _createTextVNode$1("样本不足")
                                          ], 64)),
                                      _createVNode$1(_component_VIcon, {
                                        icon: "mdi-chevron-down",
                                        size: "18",
                                        "aria-hidden": "true"
                                      })
                                    ])
                                  ])
                                ]),
                                _createElementVNode$1("dl", _hoisted_33$1, [
                                  _createElementVNode$1("div", null, [
                                    _cache[21] || (_cache[21] = _createElementVNode$1("dt", null, "实测", -1)),
                                    _createElementVNode$1("dd", null, _toDisplayString$1(_unref$1(sampleDuration)(group[period.value])) + " · 主种上传 " + _toDisplayString$1(volume(group[period.value], 'main_uploaded')) + " · 辅种上传 " + _toDisplayString$1(volume(group[period.value], 'aux_uploaded')) + " · 下载 " + _toDisplayString$1(volume(group[period.value], 'downloaded')), 1)
                                  ]),
                                  (group.reason)
                                    ? (_openBlock$1(), _createElementBlock$1("div", _hoisted_34$1, [
                                        _cache[22] || (_cache[22] = _createElementVNode$1("dt", null, "上轮清理", -1)),
                                        _createElementVNode$1("dd", null, _toDisplayString$1(group.reason), 1)
                                      ]))
                                    : _createCommentVNode$1("", true),
                                  (group.tracker_reason)
                                    ? (_openBlock$1(), _createElementBlock$1("div", _hoisted_35$1, [
                                        _cache[23] || (_cache[23] = _createElementVNode$1("dt", null, "Tracker", -1)),
                                        _createElementVNode$1("dd", null, _toDisplayString$1(group.tracker_reason), 1)
                                      ]))
                                    : _createCommentVNode$1("", true),
                                  (group.eta > 0)
                                    ? (_openBlock$1(), _createElementBlock$1("div", _hoisted_36$1, [
                                        _cache[24] || (_cache[24] = _createElementVNode$1("dt", null, "常规时间条件", -1)),
                                        _createElementVNode$1("dd", null, "预计 " + _toDisplayString$1(_unref$1(formatDateTime)(group.eta * 1000)) + " 满足保留期和闲置要求。再次活动会顺延，实际回收还需复核。", 1)
                                      ]))
                                    : _createCommentVNode$1("", true),
                                  (report.value.low_yield_mib > 0 && group.low_preview)
                                    ? (_openBlock$1(), _createElementBlock$1("div", _hoisted_37$1, [
                                        _cache[25] || (_cache[25] = _createElementVNode$1("dt", null, "24 小时试算", -1)),
                                        _createElementVNode$1("dd", null, _toDisplayString$1(group.low_preview), 1)
                                      ]))
                                    : _createCommentVNode$1("", true),
                                  _createElementVNode$1("div", null, [
                                    _cache[26] || (_cache[26] = _createElementVNode$1("dt", null, "主种哈希", -1)),
                                    _createElementVNode$1("dd", null, _toDisplayString$1(group.hash), 1)
                                  ])
                                ])
                              ]))
                            }), 128))
                          ], 64))
                        : (_openBlock$1(), _createElementBlock$1("p", _hoisted_38$1, "当前没有可核对的文件组。"))
                    ])
                  ], 64))
                : _createCommentVNode$1("", true)
            ]),
            _: 1
          })
        ]),
        _: 1
      })
    ]),
    _: 1
  }, 8, ["model-value", "fullscreen"]))
}
}

};
const YieldAnalysis = /*#__PURE__*/_export_sfc(_sfc_main$1, [['__scopeId',"data-v-63155de8"]]);

const {resolveComponent:_resolveComponent,createVNode:_createVNode,createElementVNode:_createElementVNode,createTextVNode:_createTextVNode,withCtx:_withCtx,toDisplayString:_toDisplayString,Fragment:_Fragment,openBlock:_openBlock,createElementBlock:_createElementBlock,createCommentVNode:_createCommentVNode,createBlock:_createBlock,unref:_unref,renderList:_renderList,mergeProps:_mergeProps,withModifiers:_withModifiers,createSlots:_createSlots,withKeys:_withKeys,normalizeClass:_normalizeClass,normalizeStyle:_normalizeStyle} = await importShared('vue');


const _hoisted_1 = { class: "brushflow-page__header" };
const _hoisted_2 = { class: "brushflow-page__identity" };
const _hoisted_3 = { class: "d-flex align-center ga-2" };
const _hoisted_4 = { class: "brushflow-usage" };
const _hoisted_5 = { key: 0 };
const _hoisted_6 = { key: 1 };
const _hoisted_7 = { key: 2 };
const _hoisted_8 = { class: "brushflow-page__actions" };
const _hoisted_9 = { key: 0 };
const _hoisted_10 = {
  key: 1,
  class: "report-row"
};
const _hoisted_11 = { key: 0 };
const _hoisted_12 = { key: 0 };
const _hoisted_13 = { key: 1 };
const _hoisted_14 = { key: 0 };
const _hoisted_15 = { key: 1 };
const _hoisted_16 = { class: "text-caption text-medium-emphasis" };
const _hoisted_17 = {
  key: 2,
  class: "report-row"
};
const _hoisted_18 = {
  key: 3,
  class: "report-row"
};
const _hoisted_19 = { key: 1 };
const _hoisted_20 = { class: "text-caption text-medium-emphasis" };
const _hoisted_21 = { key: 0 };
const _hoisted_22 = { key: 2 };
const _hoisted_23 = { key: 3 };
const _hoisted_24 = { key: 4 };
const _hoisted_25 = { key: 5 };
const _hoisted_26 = {
  key: 6,
  role: "alert"
};
const _hoisted_27 = { key: 7 };
const _hoisted_28 = {
  key: 4,
  class: "text-caption text-medium-emphasis"
};
const _hoisted_29 = {
  key: 5,
  open: ""
};
const _hoisted_30 = {
  class: "report-skips",
  role: "region",
  "aria-label": "各组跳过原因",
  tabindex: "0"
};
const _hoisted_31 = ["onToggle"];
const _hoisted_32 = { key: 0 };
const _hoisted_33 = { key: 0 };
const _hoisted_34 = { key: 1 };
const _hoisted_35 = {
  key: 2,
  class: "text-medium-emphasis"
};
const _hoisted_36 = {
  key: 1,
  class: "text-caption text-medium-emphasis"
};
const _hoisted_37 = { key: 1 };
const _hoisted_38 = { class: "report-row" };
const _hoisted_39 = { class: "report-row" };
const _hoisted_40 = { key: 0 };
const _hoisted_41 = { class: "report-row" };
const _hoisted_42 = { class: "report-row" };
const _hoisted_43 = {
  key: 0,
  class: "text-warning"
};
const _hoisted_44 = { key: 1 };
const _hoisted_45 = { class: "report-row" };
const _hoisted_46 = { class: "report-row" };
const _hoisted_47 = { class: "report-row" };
const _hoisted_48 = {
  key: 7,
  role: "alert"
};
const _hoisted_49 = { key: 8 };
const _hoisted_50 = { key: 9 };
const _hoisted_51 = {
  key: 10,
  role: "alert"
};
const _hoisted_52 = { key: 12 };
const _hoisted_53 = { key: 0 };
const _hoisted_54 = { key: 1 };
const _hoisted_55 = { key: 13 };
const _hoisted_56 = { key: 0 };
const _hoisted_57 = ["title"];
const _hoisted_58 = {
  key: 3,
  class: "brushflow-loading"
};
const _hoisted_59 = {
  key: 4,
  class: "brushflow-empty"
};
const _hoisted_60 = { class: "brushflow-layout" };
const _hoisted_61 = { class: "brushflow-task-list" };
const _hoisted_62 = ["draggable", "onDragstart", "onDrop", "onKeydown", "aria-pressed", "onClick"];
const _hoisted_63 = { class: "brushflow-task-item__title" };
const _hoisted_64 = ["title"];
const _hoisted_65 = { class: "rail-tags" };
const _hoisted_66 = ["title"];
const _hoisted_67 = ["title"];
const _hoisted_68 = { class: "rail-details" };
const _hoisted_69 = { class: "rail-row" };
const _hoisted_70 = { class: "rail-pill" };
const _hoisted_71 = { class: "rail-row" };
const _hoisted_72 = ["title"];
const _hoisted_73 = { class: "task-card-actions" };
const _hoisted_74 = {
  key: 0,
  class: "brushflow-workspace"
};
const _hoisted_75 = { class: "brushflow-task-head" };
const _hoisted_76 = { class: "brushflow-task-head__identity" };
const _hoisted_77 = { class: "brushflow-task-head__title" };
const _hoisted_78 = { class: "brushflow-task-head__actions" };
const _hoisted_79 = { class: "brushflow-stat-grid" };
const _hoisted_80 = { key: 0 };
const _hoisted_81 = { key: 1 };
const _hoisted_82 = { class: "brushflow-overview-grid" };
const _hoisted_83 = { class: "brushflow-panel__head" };
const _hoisted_84 = { class: "brushflow-facts" };
const _hoisted_85 = { key: 0 };
const _hoisted_86 = { class: "brushflow-panel__head" };
const _hoisted_87 = { class: "text-body-2 text-medium-emphasis" };
const _hoisted_88 = { class: "brushflow-run-summary" };
const _hoisted_89 = { class: "brushflow-panel__head" };
const _hoisted_90 = { class: "brushflow-panel__title-row" };
const _hoisted_91 = { class: "torrent-title-cell" };
const _hoisted_92 = { class: "brushflow-mobile-torrents" };
const _hoisted_93 = { class: "brushflow-mobile-torrent__head" };
const _hoisted_94 = { class: "brushflow-mobile-torrent__meta" };
const _hoisted_95 = { class: "text-body-2 text-medium-emphasis" };
const _hoisted_96 = {
  key: 0,
  class: "brushflow-table-empty"
};
const _hoisted_97 = { class: "brushflow-diagnostic-head" };
const _hoisted_98 = { class: "text-subtitle-1 font-weight-medium" };
const _hoisted_99 = { class: "text-body-2 text-medium-emphasis" };
const _hoisted_100 = { class: "brushflow-diagnostic-grid" };
const _hoisted_101 = { class: "brushflow-pipeline" };
const _hoisted_102 = { class: "brushflow-pipeline__index" };
const _hoisted_103 = {
  key: 0,
  class: "brushflow-reasons"
};
const _hoisted_104 = { class: "brushflow-reason__track" };
const _hoisted_105 = {
  key: 1,
  class: "brushflow-table-empty"
};
const _hoisted_106 = { class: "brushflow-events" };
const _hoisted_107 = {
  key: 1,
  class: "text-error"
};
const _hoisted_108 = {
  key: 0,
  class: "brushflow-table-empty"
};
const _hoisted_109 = { class: "brushflow-config-grid" };
const _hoisted_110 = { class: "brushflow-facts brushflow-facts--two" };
const _hoisted_111 = { class: "brushflow-config-actions" };

const {computed,inject,onMounted,onUnmounted,ref,watch} = await importShared('vue');


const _sfc_main = {
  __name: 'BrushFlowWorkbench',
  props: {
  api: { type: Object, default: () => ({}) },
  pluginId: { type: String, default: 'BrushFlow' },
  initialTab: { type: String, default: 'overview' },
  showClose: { type: Boolean, default: false },
  compact: { type: Boolean, default: false },
},
  emits: ['close', 'action'],
  setup(__props, { expose: __expose, emit: __emit }) {

const props = __props;

const emit = __emit;
const loading = ref(false);
const taskLoading = ref(false);
const saving = ref(false);
const dragged = ref('');
const error = ref('');
const status = ref({
  enabled: false,
  show_sidebar_nav: true,
  summary: {},
  tasks: [],
  options: { sites: [], downloaders: [] },
});
const slots = computed(() => status.value?.slot_snapshot || {});
const capacity = computed(() => status.value?.capacity_preview || {});
const stallReclaim = computed(() => status.value?.stall_reclaim || {});
const lastReclaim = computed(() => stallReportText(stallReclaim.value.last));
const skippedGroups = computed(() => capacitySkipGroups(capacity.value));
const skippedCount = computed(() => skippedGroups.value.reduce((total, group) => total + group.count, 0));
const expandedReasons = ref(new Set());
function toggleSkipReason(reason, open) {
  if (open) expandedReasons.value.add(reason);
  else expandedReasons.value.delete(reason);
}
const taskDetail = ref(null);
const selectedTaskId = ref('');
const activeTab = ref(props.initialTab);
const torrentState = ref('active');
const torrentPage = ref(1);
const editorOpen = ref(false);
const editorTask = ref(cloneTask());
const deleteDialog = ref(false);
const clearDialog = ref(false);
const settingsOpen = ref(false);
const settingsTab = ref('general');
const settingsError = ref('');
let detailRequest = 0;
const reportOpen = ref(false);
const yieldOpen = ref(false);
const showFiles = ref(false);
watch(reportOpen, () => {
  showFiles.value = false;
  expandedReasons.value.clear();
});
const reportWarnings = computed(() => {
  const reasons = [];
  if (slots.value.unavailable) reasons.push('下载器状态不可用，已暂缓添加');
  if (capacity.value.status === 'verification_failed') reasons.push('退种结果未确认，已停止后续清理');
  if (capacity.value.partial) reasons.push('部分任务已退出，共用文件已保留');
  if (capacity.value.status === 'files_held') reasons.push('已退出任务，有文件待核对');
  if (stallReclaim.value.pending) reasons.push('停滞回收结果待核实');
  const alerts = Object.values(status.value.stall_alerts || {}).reduce((n, items) => n + Object.keys(items || {}).length, 0);
  if (alerts) reasons.push(`${alerts} 条停滞提醒`);
  return reasons
});
const usage = computed(() => {
  const bytes = status.value.summary?.seeding_size;
  const gib = Number.isFinite(bytes) ? bytes / 1024 ** 3 : capacity.value.after_gb ?? capacity.value.before_gb;
  return Number.isFinite(gib) ? gib.toFixed(1) + ' GiB' : ''
});
const hostToast = inject('moviepilot:toast', null);
let refreshTimer;

const pluginBase = computed(() => `plugin/${props.pluginId || 'BrushFlow'}`);
const tasks = computed(() => status.value.tasks || []);
const selectedTask = computed(() => tasks.value.find(item => item.id === selectedTaskId.value) || null);
const selectedState = computed(() => taskStateMeta(selectedTask.value?.state));
const taskConfig = computed(() => taskDetail.value?.task || {});
const taskRuns = computed(() => taskDetail.value?.runs || []);
const latestBrushRun = computed(() => taskRuns.value.find(item => item.kind === 'brush') || null);
const torrentData = computed(() => taskDetail.value?.torrents || { items: [], total: 0, page: 1, page_size: 50 });
const totalTorrentPages = computed(() => Math.max(Math.ceil(torrentData.value.total / torrentData.value.page_size), 1));
const seedingPercent = computed(() => {
  const limit = Number(taskConfig.value.disksize || 0) * 1024 ** 3;
  if (!limit) return 0
  return Math.min(Math.round((Number(selectedTask.value?.seeding_size || 0) * 100) / limit), 100)
});
const reasonEntries = computed(() => {
  const reasons = latestBrushRun.value?.reason_counts || {};
  return Object.entries(reasons)
    .map(([label, count]) => ({ label, count: Number(count || 0) }))
    .sort((left, right) => right.count - left.count)
});
const maxReasonCount = computed(() => Math.max(1, ...reasonEntries.value.map(item => item.count)));
const pipelineStages = computed(() => {
  const run = latestBrushRun.value || {};
  const sourceCount = Number(run.source_count || 0);
  const candidateCount = Number(run.candidate_count || 0);
  const addedCount = Number(run.added_count || 0);
  return [
    { title: '获取站点种子', detail: taskConfig.value.rss_support ? 'RSS' : '站点列表页', count: sourceCount },
    { title: '排除订阅内容', detail: `排除 ${Number(run.subscription_excluded || 0)} 个`, count: candidateCount },
    { title: '选种条件过滤', detail: `过滤 ${Number(run.filtered_count || 0)} 个`, count: addedCount },
    { title: '添加下载任务', detail: run.success === false ? '执行失败' : addedCount ? '下载器已确认' : '暂无新增', count: addedCount },
  ]
});

const torrentHeaders = [
  { title: '种子', key: 'title', sortable: false },
  { title: '状态', key: 'status', sortable: false },
  { title: '大小', key: 'size', align: 'end', sortable: false },
  { title: '上传', key: 'uploaded', align: 'end', sortable: false },
  { title: '分享率', key: 'ratio', align: 'end', sortable: false },
  { title: '处理条件', key: 'policy', sortable: false },
];

// 通过宿主注入的 Toast 显示操作结果，不在插件内创建第二套通知层。
function notify(text, color = 'success') {
  const method = ['error', 'info', 'warning', 'success'].includes(color) ? color : 'success';
  if (typeof hostToast?.[method] === 'function') {
    hostToast[method](text);
  } else if (method === 'error') {
    error.value = text;
  }
}

async function sortTasks(from, to) {
  if (saving.value || !from || from === to) return
  saving.value = true;
  try {
    unwrapResponse(await props.api.post(`${pluginBase.value}/tasks/order`, { ids: orderedIds(tasks.value, from, to) }));
    await loadStatus({ loadDetail: false });
    notify('任务顺序已保存，编辑任务不会改变位置');
  } catch (err) { error.value = err?.message || '保存任务顺序失败'; }
  finally { saving.value = false; }
}
function moveTask(id, delta) {
  const other = tasks.value[tasks.value.findIndex(t => t.id === id) + delta];
  if (other) return sortTasks(id, other.id)
}
function startTaskDrag(event, id) {
  dragged.value = id;
  event.dataTransfer?.setData('text/plain', id);
  if (event.dataTransfer) event.dataTransfer.effectAllowed = 'move';
}

// 从插件状态接口加载全局设置和任务摘要。
async function loadStatus({ preserveSelection = true, loadDetail = true } = {}) {
  loading.value = true;
  error.value = '';
  try {
    const data = unwrapResponse(await props.api.get(`${pluginBase.value}/status`));
    status.value = data || status.value;
    const selectedStillExists = tasks.value.some(item => item.id === selectedTaskId.value);
    if (!preserveSelection || !selectedStillExists) selectedTaskId.value = tasks.value[0]?.id || '';
    if (loadDetail || !selectedStillExists) await loadTaskDetail();
  } catch (err) {
    error.value = err?.message || '加载刷流任务失败';
  } finally {
    loading.value = false;
  }
}

// 加载选中任务的配置、诊断记录和当前分页种子。
async function loadTaskDetail() {
  const request = ++detailRequest;
  const id = selectedTaskId.value;
  if (taskDetail.value?.task?.id !== id) taskDetail.value = null;
  if (!selectedTaskId.value) {
    taskLoading.value = false;
    return
  }
  taskLoading.value = true;
  try {
    const query = `state=${torrentState.value}&page=${torrentPage.value}&page_size=50`;
    const detail = unwrapResponse(await props.api.get(`${pluginBase.value}/tasks/${id}?${query}`));
    if (request !== detailRequest || id !== selectedTaskId.value) return
    if (detail?.task?.id !== id) throw new Error('任务信息已变化，请刷新后重试')
    taskDetail.value = detail;
  } catch (err) {
    if (request !== detailRequest || id !== selectedTaskId.value) return
    taskDetail.value = null;
    error.value = err?.message || '加载任务详情失败';
  } finally {
    if (request === detailRequest) taskLoading.value = false;
  }
}

// 切换左侧任务并从第一页加载对应明细。
async function selectTask(taskId) {
  if (!taskId || (taskId === selectedTaskId.value && taskConfig.value.id === taskId)) return
  selectedTaskId.value = taskId;
  torrentState.value = 'active';
  torrentPage.value = 1;
  await loadTaskDetail();
}

// 同时刷新任务摘要和当前任务详情。
async function refreshAll(showMessage = false) {
  await loadStatus();
  if (showMessage) notify('刷流任务数据已刷新');
  emit('action');
}

// 打开一个空白任务草稿。
function openCreateTask() {
  editorTask.value = cloneTask({
    dedupe_downloaders: status.value.options.downloaders.map(item => item.value),
  });
  editorOpen.value = true;
}

// 打开当前任务的服务端配置快照。
async function editTaskCard(id) {
  await selectTask(id);
  if (id === selectedTaskId.value) openEditTask();
}

function openEditTask() {
  if (taskLoading.value || !taskConfig.value.id || taskConfig.value.id !== selectedTaskId.value) return
  editorTask.value = cloneTask(taskConfig.value);
  editorOpen.value = true;
}

// 通过任务 API 创建或更新任务并刷新调度状态。
async function saveTask(task) {
  saving.value = true;
  try {
    const response = task.id
      ? await props.api.put(`${pluginBase.value}/tasks/${task.id}`, task)
      : await props.api.post(`${pluginBase.value}/tasks`, task);
    const detail = unwrapResponse(response);
    editorOpen.value = false;
    selectedTaskId.value = detail?.task?.id || task.id || selectedTaskId.value;
    await loadStatus();
    notify(task.id ? '刷流任务已更新' : '刷流任务已创建');
  } catch (err) {
    notify(err?.message || '保存刷流任务失败', 'error');
  } finally {
    saving.value = false;
  }
}

// 切换当前任务启停状态并立即重建宿主调度。
async function toggleSelectedTask() {
  if (!selectedTask.value) return
  saving.value = true;
  try {
    unwrapResponse(
      await props.api.post(`${pluginBase.value}/tasks/${selectedTaskId.value}/state`, {
        enabled: !selectedTask.value.enabled,
      }),
    );
    await loadStatus();
    notify(selectedTask.value?.enabled ? '刷流任务已启用' : '刷流任务已暂停');
  } catch (err) {
    notify(err?.message || '更新任务状态失败', 'error');
  } finally {
    saving.value = false;
  }
}

// 提交一次刷流刷新或种子检查操作。
async function runOperation(operation) {
  if (!selectedTaskId.value) return
  saving.value = true;
  try {
    const path = operation === 'brush' ? 'run' : 'check';
    unwrapResponse(await props.api.post(`${pluginBase.value}/tasks/${selectedTaskId.value}/${path}`, {}));
    await loadStatus();
    notify(operation === 'brush' ? '刷流刷新已提交' : '已提交检查预览，不会修改下载器');
  } catch (err) {
    notify(err?.message || '提交任务失败', 'error');
  } finally {
    saving.value = false;
  }
}

function openSettings(tab = 'general') {
  if (loading.value || saving.value) return
  reportOpen.value = false;
  settingsTab.value = tab;
  settingsError.value = '';
  settingsOpen.value = true;
}

async function saveSettings(draft) {
  if (saving.value) return
  saving.value = true;
  settingsError.value = '';
  try {
    const payload = normalizeSettings(draft);
    status.value = unwrapResponse(await props.api.post(`${pluginBase.value}/settings`, payload));
    settingsOpen.value = false;
    await loadStatus();
    notify('全局设置已保存');
  } catch (err) {
    settingsError.value = err?.message || '保存全局设置失败，请稍后重试';
  } finally {
    saving.value = false;
  }
}

// 删除当前没有活跃种子的任务。
async function confirmDeleteTask() {
  saving.value = true;
  try {
    unwrapResponse(await props.api.delete(`${pluginBase.value}/tasks/${selectedTaskId.value}`));
    deleteDialog.value = false;
    selectedTaskId.value = '';
    await loadStatus({ preserveSelection: false });
    notify('刷流任务已删除');
  } catch (err) {
    notify(err?.message || '删除刷流任务失败', 'error');
  } finally {
    saving.value = false;
  }
}

// 清空当前任务的统计、诊断与种子记录。
async function confirmClearTask() {
  saving.value = true;
  try {
    taskDetail.value = unwrapResponse(
      await props.api.post(`${pluginBase.value}/tasks/${selectedTaskId.value}/clear`, {}),
    );
    clearDialog.value = false;
    await loadStatus();
    notify('任务数据已清除');
  } catch (err) {
    notify(err?.message || '清除任务数据失败', 'error');
  } finally {
    saving.value = false;
  }
}

// 切换活跃或已删除种子分页视图。
async function changeTorrentState(value) {
  torrentState.value = value;
  torrentPage.value = 1;
  await loadTaskDetail();
}

// 加载指定页的种子记录。
async function changeTorrentPage(value) {
  torrentPage.value = value;
  await loadTaskDetail();
}

const taskDeletePolicy = computed(() => {
  if (status.value.global_proxy_delete) {
    return taskConfig.value.proxy_delete ? globalDeleteSections(status.value, taskConfig.value) : '不参与全局托管'
  }
  if (status.value.guarded_delete_enabled) return '全局托管未开启，暂停自动删除'
  return taskConfig.value.proxy_delete ? `任务动态清理，${taskConfig.value.delete_size_range || '未设置阈值'} GiB` : '普通模式，满足任一条件'
});

// 根据配置生成当前种子的下一项处理条件摘要。
function torrentPolicy(item) {
  if (item.deleted) return item.delete_reason || '已删除'
  if (status.value.global_proxy_delete) return taskDeletePolicy.value
  if (item.hit_and_run && taskConfig.value.hr_seed_time) return `H&R ${taskConfig.value.hr_seed_time} 小时`
  if (taskConfig.value.seed_time) return `${taskConfig.value.seed_time} 小时后检查`
  if (taskConfig.value.seed_ratio) return `分享率 ${taskConfig.value.seed_ratio}`
  return taskConfig.value.proxy_delete ? '动态删种托管' : '等待删除条件'
}

// Status labels never contain policy descriptions or deletion reasons.
const torrentStateText = torrentStateLabel;
const taskPolicyShort = computed(() => {
  if (status.value.global_proxy_delete) return taskConfig.value.proxy_delete ? globalDeleteSummary(status.value, taskConfig.value) : '不参与全局托管'
  if (status.value.guarded_delete_enabled) return '暂停自动删除'
  return taskConfig.value.proxy_delete ? '任务动态清理' : '满足任一条件'
});
function torrentPolicyShort(item) {
  if (item.deleted) return '查看删除原因'
  if (item.hit_and_run) return 'H&R 条件与保护规则'
  return taskPolicyShort.value
}

// 将站点分享率状态格式化为当前值、无限或暂无数据。
function formatSiteRatio(siteRatio) {
  if (!siteRatio?.available) return '-'
  if (siteRatio.unlimited) return '∞'
  return Number(siteRatio.current || 0).toFixed(2)
}

watch(
  () => props.initialTab,
  value => {
    if (value) activeTab.value = value;
  },
);

onMounted(async () => {
  await loadStatus({ preserveSelection: false });
  refreshTimer = window.setInterval(() => {
    if (!editorOpen.value && !settingsOpen.value && !yieldOpen.value && !deleteDialog.value && !clearDialog.value && document.visibilityState === 'visible') loadStatus();
  }, 30000);
});

onUnmounted(() => {
  if (refreshTimer) window.clearInterval(refreshTimer);
});

__expose({ loadStatus, refreshAll, loading, saving });

return (_ctx, _cache) => {
  const _component_VIcon = _resolveComponent("VIcon");
  const _component_VBtn = _resolveComponent("VBtn");
  const _component_VAlert = _resolveComponent("VAlert");
  const _component_VToolbarTitle = _resolveComponent("VToolbarTitle");
  const _component_VToolbar = _resolveComponent("VToolbar");
  const _component_VDivider = _resolveComponent("VDivider");
  const _component_VCardText = _resolveComponent("VCardText");
  const _component_VCardActions = _resolveComponent("VCardActions");
  const _component_VCard = _resolveComponent("VCard");
  const _component_VDialog = _resolveComponent("VDialog");
  const _component_VSkeletonLoader = _resolveComponent("VSkeletonLoader");
  const _component_VListItem = _resolveComponent("VListItem");
  const _component_VSelect = _resolveComponent("VSelect");
  const _component_VChip = _resolveComponent("VChip");
  const _component_VSheet = _resolveComponent("VSheet");
  const _component_VAvatar = _resolveComponent("VAvatar");
  const _component_VTooltip = _resolveComponent("VTooltip");
  const _component_VTab = _resolveComponent("VTab");
  const _component_VTabs = _resolveComponent("VTabs");
  const _component_VProgressLinear = _resolveComponent("VProgressLinear");
  const _component_VBtnToggle = _resolveComponent("VBtnToggle");
  const _component_VDataTable = _resolveComponent("VDataTable");
  const _component_VPagination = _resolveComponent("VPagination");
  const _component_VWindowItem = _resolveComponent("VWindowItem");
  const _component_VWindow = _resolveComponent("VWindow");
  const _component_VSpacer = _resolveComponent("VSpacer");

  return (_openBlock(), _createElementBlock("div", {
    class: _normalizeClass(["brushflow-page", { 'brushflow-page--compact': __props.compact }])
  }, [
    _createElementVNode("header", _hoisted_1, [
      _createElementVNode("div", _hoisted_2, [
        _createVNode(_component_VIcon, {
          icon: "mdi-sync",
          color: "primary",
          size: "28"
        }),
        _createElementVNode("div", null, [
          _createElementVNode("div", _hoisted_3, [
            _cache[30] || (_cache[30] = _createElementVNode("h1", null, "站点刷流", -1)),
            _createVNode(_component_VBtn, {
              variant: "text",
              color: "primary",
              size: "small",
              "append-icon": "mdi-chevron-right",
              "aria-haspopup": "dialog",
              "aria-expanded": reportOpen.value,
              onClick: _cache[0] || (_cache[0] = $event => (reportOpen.value = true))
            }, {
              default: _withCtx(() => [...(_cache[29] || (_cache[29] = [
                _createTextVNode("运行详情", -1)
              ]))]),
              _: 1
            }, 8, ["aria-expanded"])
          ]),
          _createElementVNode("p", _hoisted_4, [
            (slots.value.at && !slots.value.unavailable)
              ? (_openBlock(), _createElementBlock("span", _hoisted_5, [
                  _createTextVNode("下载位 " + _toDisplayString(slots.value.used), 1),
                  (slots.value.limit)
                    ? (_openBlock(), _createElementBlock(_Fragment, { key: 0 }, [
                        _createTextVNode(" / " + _toDisplayString(slots.value.limit), 1)
                      ], 64))
                    : _createCommentVNode("", true)
                ]))
              : _createCommentVNode("", true),
            (usage.value)
              ? (_openBlock(), _createElementBlock("span", _hoisted_6, "刷流占用 " + _toDisplayString(usage.value), 1))
              : _createCommentVNode("", true),
            (!usage.value && !slots.value.at)
              ? (_openBlock(), _createElementBlock("span", _hoisted_7, "多站点任务独立调度与托管"))
              : _createCommentVNode("", true)
          ])
        ])
      ]),
      _createElementVNode("div", _hoisted_8, [
        _createVNode(_component_VBtn, {
          "prepend-icon": "mdi-chart-line",
          variant: "text",
          color: "primary",
          "aria-haspopup": "dialog",
          "aria-expanded": yieldOpen.value,
          onClick: _cache[1] || (_cache[1] = $event => (yieldOpen.value = true))
        }, {
          default: _withCtx(() => [...(_cache[31] || (_cache[31] = [
            _createTextVNode("收益分析", -1)
          ]))]),
          _: 1
        }, 8, ["aria-expanded"]),
        _createVNode(_component_VBtn, {
          "prepend-icon": "mdi-tune-variant",
          variant: "tonal",
          disabled: loading.value || saving.value,
          onClick: _cache[2] || (_cache[2] = $event => (openSettings()))
        }, {
          default: _withCtx(() => [...(_cache[32] || (_cache[32] = [
            _createTextVNode("全局设置", -1)
          ]))]),
          _: 1
        }, 8, ["disabled"]),
        (tasks.value.length)
          ? (_openBlock(), _createBlock(_component_VBtn, {
              key: 0,
              "prepend-icon": "mdi-plus",
              variant: "flat",
              color: "primary",
              disabled: saving.value,
              onClick: openCreateTask
            }, {
              default: _withCtx(() => [...(_cache[33] || (_cache[33] = [
                _createTextVNode("新建任务", -1)
              ]))]),
              _: 1
            }, 8, ["disabled"]))
          : _createCommentVNode("", true),
        (__props.showClose)
          ? (_openBlock(), _createBlock(_component_VBtn, {
              key: 1,
              icon: "mdi-close",
              variant: "text",
              "aria-label": "关闭",
              onClick: _cache[3] || (_cache[3] = $event => (emit('close')))
            }))
          : _createCommentVNode("", true)
      ])
    ]),
    _createVNode(YieldAnalysis, {
      modelValue: yieldOpen.value,
      "onUpdate:modelValue": _cache[4] || (_cache[4] = $event => ((yieldOpen).value = $event)),
      api: __props.api,
      base: pluginBase.value
    }, null, 8, ["modelValue", "api", "base"]),
    (reportWarnings.value.length)
      ? (_openBlock(), _createBlock(_component_VAlert, {
          key: 0,
          type: "warning",
          density: "compact",
          variant: "tonal"
        }, {
          default: _withCtx(() => [
            _createTextVNode(_toDisplayString(reportWarnings.value.join(' · ')) + " ", 1),
            _createVNode(_component_VBtn, {
              variant: "text",
              size: "small",
              onClick: _cache[5] || (_cache[5] = $event => (reportOpen.value = true))
            }, {
              default: _withCtx(() => [...(_cache[34] || (_cache[34] = [
                _createTextVNode("查看详情", -1)
              ]))]),
              _: 1
            })
          ]),
          _: 1
        }))
      : _createCommentVNode("", true),
    _createVNode(_component_VDialog, {
      modelValue: reportOpen.value,
      "onUpdate:modelValue": _cache[10] || (_cache[10] = $event => ((reportOpen).value = $event)),
      scrollable: "",
      "max-width": "720",
      "aria-label": "运行详情"
    }, {
      default: _withCtx(() => [
        _createVNode(_component_VCard, null, {
          default: _withCtx(() => [
            _createVNode(_component_VToolbar, {
              color: "transparent",
              density: "comfortable"
            }, {
              default: _withCtx(() => [
                _createVNode(_component_VToolbarTitle, null, {
                  default: _withCtx(() => [...(_cache[35] || (_cache[35] = [
                    _createTextVNode("运行详情", -1)
                  ]))]),
                  _: 1
                }),
                _createVNode(_component_VBtn, {
                  icon: "mdi-close",
                  variant: "text",
                  "aria-label": "关闭运行详情",
                  onClick: _cache[6] || (_cache[6] = $event => (reportOpen.value = false))
                })
              ]),
              _: 1
            }),
            _createVNode(_component_VCardText, { class: "capacity-report" }, {
              default: _withCtx(() => [
                _cache[47] || (_cache[47] = _createElementVNode("h3", null, "下载位与容量", -1)),
                (!slots.value.at && !capacity.value.started_at && !usage.value)
                  ? (_openBlock(), _createElementBlock("p", _hoisted_9, "等待首次检查"))
                  : _createCommentVNode("", true),
                (slots.value.at)
                  ? (_openBlock(), _createElementBlock("div", _hoisted_10, [
                      _cache[36] || (_cache[36] = _createElementVNode("span", null, "下载位", -1)),
                      _createElementVNode("div", null, [
                        (slots.value.unavailable)
                          ? (_openBlock(), _createElementBlock("strong", _hoisted_11, "下载器状态不可用，暂缓添加"))
                          : (_openBlock(), _createElementBlock(_Fragment, { key: 1 }, [
                              _createElementVNode("strong", null, [
                                _createTextVNode("占用 " + _toDisplayString(slots.value.used), 1),
                                (slots.value.limit)
                                  ? (_openBlock(), _createElementBlock(_Fragment, { key: 0 }, [
                                      _createTextVNode(" / " + _toDisplayString(slots.value.limit), 1)
                                    ], 64))
                                  : _createCommentVNode("", true)
                              ]),
                              (slots.value.limit && slots.value.used >= slots.value.limit)
                                ? (_openBlock(), _createElementBlock("span", _hoisted_12, " · 暂无空位，所有站点等待"))
                                : _createCommentVNode("", true),
                              (slots.value.stalled || slots.value.reserved)
                                ? (_openBlock(), _createElementBlock("div", _hoisted_13, [
                                    (slots.value.stalled)
                                      ? (_openBlock(), _createElementBlock("span", _hoisted_14, _toDisplayString(slots.value.stalled) + " 个等待下载数据", 1))
                                      : _createCommentVNode("", true),
                                    (slots.value.reserved)
                                      ? (_openBlock(), _createElementBlock("span", _hoisted_15, _toDisplayString(slots.value.reserved) + " 个等待下载器确认", 1))
                                      : _createCommentVNode("", true)
                                  ]))
                                : _createCommentVNode("", true)
                            ], 64)),
                        _createElementVNode("div", _hoisted_16, "最近检查 " + _toDisplayString(_unref(formatDateTime)(slots.value.at * 1000)), 1)
                      ])
                    ]))
                  : _createCommentVNode("", true),
                (usage.value)
                  ? (_openBlock(), _createElementBlock("div", _hoisted_17, [
                      _cache[37] || (_cache[37] = _createElementVNode("span", null, "刷流占用", -1)),
                      _createElementVNode("strong", null, [
                        _createTextVNode(_toDisplayString(usage.value), 1),
                        (status.value.global_disksize)
                          ? (_openBlock(), _createElementBlock(_Fragment, { key: 0 }, [
                              _createTextVNode(" / " + _toDisplayString(status.value.global_disksize) + " GiB", 1)
                            ], 64))
                          : _createCommentVNode("", true)
                      ])
                    ]))
                  : _createCommentVNode("", true),
                (capacity.value.started_at)
                  ? (_openBlock(), _createElementBlock("div", _hoisted_18, [
                      _cache[38] || (_cache[38] = _createElementVNode("span", null, "上轮核验", -1)),
                      _createElementVNode("div", null, [
                        _createTextVNode(_toDisplayString(capacity.value.before_gb) + " GiB", 1),
                        (capacity.value.after_gb != null)
                          ? (_openBlock(), _createElementBlock(_Fragment, { key: 0 }, [
                              _createTextVNode(" → " + _toDisplayString(capacity.value.after_gb) + " GiB", 1)
                            ], 64))
                          : _createCommentVNode("", true),
                        (capacity.value.high_gb)
                          ? (_openBlock(), _createElementBlock("span", _hoisted_19, " · " + _toDisplayString(capacity.value.high_gb) + " GiB 开始清理", 1))
                          : _createCommentVNode("", true),
                        _createElementVNode("div", _hoisted_20, [
                          _createTextVNode(_toDisplayString(capacity.value.started_at) + " ", 1),
                          (capacity.value.min_retention_hours != null)
                            ? (_openBlock(), _createElementBlock("span", _hoisted_21, " · 当时最低保留期 " + _toDisplayString(_unref(retentionLabel)(capacity.value.min_retention_hours)), 1))
                            : _createCommentVNode("", true)
                        ]),
                        (capacity.value.status === 'below_threshold')
                          ? (_openBlock(), _createElementBlock("div", _hoisted_22, "未达到清理阈值。"))
                          : (capacity.value.status === 'no_eligible_group')
                            ? (_openBlock(), _createElementBlock("div", _hoisted_23, "本轮没有符合回收条件的任务。"))
                            : (capacity.value.status === 'target_reached')
                              ? (_openBlock(), _createElementBlock("div", _hoisted_24, "已达到停止清理的目标。"))
                              : (capacity.value.status === 'preview')
                                ? (_openBlock(), _createElementBlock("div", _hoisted_25, _toDisplayString(capacity.value.mode === 'preview' ? '仅预览，未执行清理。' : '有候选任务待复核。'), 1))
                                : (capacity.value.partial)
                                  ? (_openBlock(), _createElementBlock("div", _hoisted_26, "仅部分任务退出，已保留共用文件。"))
                                  : (capacity.value.status === 'changed')
                                    ? (_openBlock(), _createElementBlock("div", _hoisted_27, "任务或引用发生变化，已停止本轮回收。"))
                                    : _createCommentVNode("", true)
                      ])
                    ]))
                  : _createCommentVNode("", true),
                (['below_threshold', 'verification_failed'].includes(capacity.value.status))
                  ? (_openBlock(), _createElementBlock("p", _hoisted_28, " 本轮未完成全部检查，以下仅显示已确认的跳过原因。 "))
                  : _createCommentVNode("", true),
                (skippedGroups.value.length)
                  ? (_openBlock(), _createElementBlock("details", _hoisted_29, [
                      _createElementVNode("summary", null, "跳过原因（" + _toDisplayString(skippedCount.value) + " 组）", 1),
                      _createElementVNode("div", _hoisted_30, [
                        (_openBlock(true), _createElementBlock(_Fragment, null, _renderList(skippedGroups.value, (group) => {
                          return (_openBlock(), _createElementBlock(_Fragment, {
                            key: group.reason
                          }, [
                            (group.items.length)
                              ? (_openBlock(), _createElementBlock("details", {
                                  key: 0,
                                  onToggle: $event => (toggleSkipReason(group.reason, $event.target.open))
                                }, [
                                  _createElementVNode("summary", null, _toDisplayString(group.reason) + " · " + _toDisplayString(group.count) + " 组", 1),
                                  (expandedReasons.value.has(group.reason))
                                    ? (_openBlock(), _createElementBlock("ol", _hoisted_32, [
                                        (_openBlock(true), _createElementBlock(_Fragment, null, _renderList(group.items, (item, index) => {
                                          return (_openBlock(), _createElementBlock("li", { key: index }, [
                                            (item.main)
                                              ? (_openBlock(), _createElementBlock("div", _hoisted_33, "主种 · " + _toDisplayString(item.main), 1))
                                              : _createCommentVNode("", true),
                                            (item.member)
                                              ? (_openBlock(), _createElementBlock("div", _hoisted_34, "受阻辅种 · " + _toDisplayString(item.member), 1))
                                              : _createCommentVNode("", true),
                                            (item.progress)
                                              ? (_openBlock(), _createElementBlock("div", _hoisted_35, _toDisplayString(item.progress), 1))
                                              : _createCommentVNode("", true)
                                          ]))
                                        }), 128))
                                      ]))
                                    : _createCommentVNode("", true),
                                  (group.items.length < group.count)
                                    ? (_openBlock(), _createElementBlock("p", _hoisted_36, " 另有 " + _toDisplayString(group.count - group.items.length) + " 组未记录明细 ", 1))
                                    : _createCommentVNode("", true)
                                ], 40, _hoisted_31))
                              : (_openBlock(), _createElementBlock("div", _hoisted_37, _toDisplayString(group.reason) + " · " + _toDisplayString(group.count) + " 组", 1))
                          ], 64))
                        }), 128))
                      ])
                    ]))
                  : _createCommentVNode("", true),
                _createVNode(_component_VDivider, { class: "my-4" }),
                _cache[48] || (_cache[48] = _createElementVNode("h3", null, "当前清理策略", -1)),
                _createElementVNode("div", _hoisted_38, [
                  _cache[39] || (_cache[39] = _createElementVNode("span", null, "最低保留期", -1)),
                  _createElementVNode("strong", null, _toDisplayString(_unref(retentionLabel)(status.value.global_min_retention_hours)), 1)
                ]),
                _createElementVNode("div", _hoisted_39, [
                  _cache[40] || (_cache[40] = _createElementVNode("span", null, "容量清理", -1)),
                  _createElementVNode("div", null, [
                    _createElementVNode("strong", null, _toDisplayString(_unref(capacityModeLabel)(status.value)), 1),
                    (_unref(iyuuReclaimActive)(status.value))
                      ? (_openBlock(), _createElementBlock("span", _hoisted_40, " · IYUU 联动回收已开启"))
                      : _createCommentVNode("", true)
                  ])
                ]),
                (status.value.global_proxy_delete && status.value.global_cleanup_mode === 'reclaim')
                  ? (_openBlock(), _createElementBlock(_Fragment, { key: 6 }, [
                      _createElementVNode("div", _hoisted_41, [
                        _cache[41] || (_cache[41] = _createElementVNode("span", null, "按需清理", -1)),
                        _createElementVNode("strong", null, _toDisplayString(_unref(onDemandActive)(status.value) ? '容量不足时按缺口回收' : '关闭'), 1)
                      ]),
                      _createElementVNode("div", _hoisted_42, [
                        _cache[42] || (_cache[42] = _createElementVNode("span", null, "小额上传例外", -1)),
                        (_unref(lowYieldReclaimActive)(status.value))
                          ? (_openBlock(), _createElementBlock("strong", _hoisted_43, "已开启 · 整组 24 小时上传不足 " + _toDisplayString(status.value.global_low_yield_mib) + " MiB 且非零 · 闲置 6 小时", 1))
                          : (_openBlock(), _createElementBlock("strong", _hoisted_44, _toDisplayString(status.value.global_low_yield_mib > 0 ? '仅预览' : '关闭'), 1))
                      ]),
                      _createElementVNode("div", _hoisted_45, [
                        _cache[44] || (_cache[44] = _createElementVNode("span", null, "排队主种", -1)),
                        _createElementVNode("div", null, [
                          _createElementVNode("strong", null, _toDisplayString(status.value.global_queued_retention_hours === 0 ? '始终保留' : '下载完成满 ' + (status.value.global_queued_retention_hours ?? 168) + ' 小时后检查'), 1),
                          _cache[43] || (_cache[43] = _createElementVNode("div", { class: "text-caption text-medium-emphasis" }, "仅适用于取消累计做种要求的站点", -1))
                        ])
                      ]),
                      _createElementVNode("div", _hoisted_46, [
                        _cache[45] || (_cache[45] = _createElementVNode("span", null, "Tracker", -1)),
                        _createElementVNode("strong", null, _toDisplayString(status.value.global_stale_demand_hours >= 48 ? `单人 ${status.value.global_stale_demand_hours} 小时 · 多人 ${Math.max(168, status.value.global_stale_demand_hours)} 小时` : '只清理无人下载的任务'), 1)
                      ])
                    ], 64))
                  : _createCommentVNode("", true),
                _createElementVNode("div", _hoisted_47, [
                  _cache[46] || (_cache[46] = _createElementVNode("span", null, "停滞回收", -1)),
                  _createElementVNode("strong", null, _toDisplayString(stallReclaim.value.enabled ? '重试耗尽后回收' : '关闭'), 1)
                ]),
                (stallReclaim.value.pending)
                  ? (_openBlock(), _createElementBlock("div", _hoisted_48, " 退种结果待核实，已暂缓停滞回收。请检查下载器中的任务和文件。 "))
                  : _createCommentVNode("", true),
                (stallReclaim.value.observing)
                  ? (_openBlock(), _createElementBlock("div", _hoisted_49, "停滞回收待复核 " + _toDisplayString(stallReclaim.value.observing) + " 条", 1))
                  : _createCommentVNode("", true),
                (lastReclaim.value)
                  ? (_openBlock(), _createElementBlock("div", _hoisted_50, "上次停滞回收 · " + _toDisplayString(lastReclaim.value), 1))
                  : _createCommentVNode("", true),
                (capacity.value.status === 'verification_failed')
                  ? (_openBlock(), _createElementBlock("div", _hoisted_51, " 上次退出任务的结果未能确认，已停止后续清理。请核对下载器中的任务和文件。 "))
                  : _createCommentVNode("", true),
                (capacity.value.started_at)
                  ? (_openBlock(), _createBlock(_component_VDivider, {
                      key: 11,
                      class: "my-4"
                    }))
                  : _createCommentVNode("", true),
                (capacity.value.deleted?.length)
                  ? (_openBlock(), _createElementBlock("details", _hoisted_52, [
                      _createElementVNode("summary", null, "本轮退种记录（" + _toDisplayString(capacity.value.deleted.length) + " 组）", 1),
                      _createElementVNode("ul", null, [
                        (_openBlock(true), _createElementBlock(_Fragment, null, _renderList(capacity.value.deleted, (g) => {
                          return (_openBlock(), _createElementBlock("li", {
                            key: g.hashes[0]
                          }, [
                            _createTextVNode(_toDisplayString(g.names.join('、')) + " · " + _toDisplayString(g.hashes.length) + " 个任务 ", 1),
                            (g.reclaimed_bytes)
                              ? (_openBlock(), _createElementBlock("span", _hoisted_53, " · 已删文件 " + _toDisplayString(_unref(formatBytes)(g.reclaimed_bytes)), 1))
                              : _createCommentVNode("", true),
                            (g.status === 'files_held')
                              ? (_openBlock(), _createElementBlock("span", _hoisted_54, " · 部分或全部文件保留，请核对"))
                              : _createCommentVNode("", true)
                          ]))
                        }), 128))
                      ])
                    ]))
                  : _createCommentVNode("", true),
                (capacity.value.groups?.length)
                  ? (_openBlock(), _createElementBlock("details", _hoisted_55, [
                      _createElementVNode("summary", null, "本轮候选任务（" + _toDisplayString(capacity.value.groups.length) + " 组）", 1),
                      _createElementVNode("ul", null, [
                        (_openBlock(true), _createElementBlock(_Fragment, null, _renderList(capacity.value.groups, (g) => {
                          return (_openBlock(), _createElementBlock("li", {
                            key: g.hashes[0]
                          }, _toDisplayString(g.names.join('、')) + " · " + _toDisplayString(_unref(formatBytes)(g.bytes)), 1))
                        }), 128))
                      ])
                    ]))
                  : _createCommentVNode("", true),
                (capacity.value.shared?.length)
                  ? (_openBlock(), _createElementBlock("details", {
                      key: 14,
                      onToggle: _cache[7] || (_cache[7] = $event => (showFiles.value = $event.target.open))
                    }, [
                      _createElementVNode("summary", null, "共享文件明细（" + _toDisplayString(capacity.value.shared.length) + " 个文件）", 1),
                      (showFiles.value)
                        ? (_openBlock(), _createElementBlock("ul", _hoisted_56, [
                            (_openBlock(true), _createElementBlock(_Fragment, null, _renderList(capacity.value.shared, (group) => {
                              return (_openBlock(), _createElementBlock("li", {
                                key: group.path
                              }, [
                                _createElementVNode("strong", null, _toDisplayString(group.path), 1),
                                (_openBlock(true), _createElementBlock(_Fragment, null, _renderList(group.hashes, (hash, index) => {
                                  return (_openBlock(), _createElementBlock("div", { key: hash }, [
                                    _createTextVNode(_toDisplayString(group.names[index]) + " · ", 1),
                                    _createElementVNode("code", { title: hash }, _toDisplayString(hash.slice(0, 10)), 9, _hoisted_57)
                                  ]))
                                }), 128))
                              ]))
                            }), 128))
                          ]))
                        : _createCommentVNode("", true)
                    ], 32))
                  : _createCommentVNode("", true),
                (_openBlock(true), _createElementBlock(_Fragment, null, _renderList(status.value?.stall_alerts, (items, id) => {
                  return (_openBlock(), _createElementBlock("div", { key: id }, [
                    (_openBlock(true), _createElementBlock(_Fragment, null, _renderList(items, (msg, h) => {
                      return (_openBlock(), _createElementBlock("div", { key: h }, _toDisplayString(tasks.value.find(t=>t.id===id)?.name||id) + " · " + _toDisplayString(h.slice(0,10)) + " · " + _toDisplayString(msg), 1))
                    }), 128))
                  ]))
                }), 128))
              ]),
              _: 1
            }),
            _createVNode(_component_VDivider),
            _createVNode(_component_VCardActions, null, {
              default: _withCtx(() => [
                _createVNode(_component_VBtn, {
                  color: "primary",
                  disabled: loading.value || saving.value,
                  onClick: _cache[8] || (_cache[8] = $event => (openSettings('capacity')))
                }, {
                  default: _withCtx(() => [...(_cache[49] || (_cache[49] = [
                    _createTextVNode("容量清理设置", -1)
                  ]))]),
                  _: 1
                }, 8, ["disabled"]),
                _createVNode(_component_VBtn, {
                  color: "primary",
                  disabled: loading.value || saving.value,
                  onClick: _cache[9] || (_cache[9] = $event => (openSettings('stall')))
                }, {
                  default: _withCtx(() => [...(_cache[50] || (_cache[50] = [
                    _createTextVNode("停滞重试设置", -1)
                  ]))]),
                  _: 1
                }, 8, ["disabled"])
              ]),
              _: 1
            })
          ]),
          _: 1
        })
      ]),
      _: 1
    }, 8, ["modelValue"]),
    (error.value)
      ? (_openBlock(), _createBlock(_component_VAlert, {
          key: 1,
          type: "error",
          variant: "tonal",
          closable: "",
          "onClick:close": _cache[11] || (_cache[11] = $event => (error.value = ''))
        }, {
          default: _withCtx(() => [
            _createTextVNode(_toDisplayString(error.value), 1)
          ]),
          _: 1
        }))
      : _createCommentVNode("", true),
    (!status.value.enabled)
      ? (_openBlock(), _createBlock(_component_VAlert, {
          key: 2,
          type: "warning",
          variant: "tonal"
        }, {
          default: _withCtx(() => [...(_cache[51] || (_cache[51] = [
            _createTextVNode(" 插件当前未启用，任务配置与历史仍可查看，启用后才会注册刷新和检查服务。 ", -1)
          ]))]),
          _: 1
        }))
      : _createCommentVNode("", true),
    (loading.value && !tasks.value.length)
      ? (_openBlock(), _createElementBlock("div", _hoisted_58, [
          _createVNode(_component_VSkeletonLoader, { type: "list-item-three-line, list-item-three-line, article" })
        ]))
      : (!tasks.value.length)
        ? (_openBlock(), _createElementBlock("div", _hoisted_59, [
            _createVNode(_component_VIcon, {
              icon: "mdi-sync-off",
              size: "52",
              color: "medium-emphasis"
            }),
            _cache[53] || (_cache[53] = _createElementVNode("div", { class: "text-h6" }, "还没有刷流任务", -1)),
            _cache[54] || (_cache[54] = _createElementVNode("div", { class: "text-body-2 text-medium-emphasis" }, "创建任务后可为每个站点分别设置刷新、筛选和删种规则", -1)),
            _createVNode(_component_VBtn, {
              color: "primary",
              variant: "flat",
              "prepend-icon": "mdi-plus",
              onClick: openCreateTask
            }, {
              default: _withCtx(() => [...(_cache[52] || (_cache[52] = [
                _createTextVNode("创建第一个任务", -1)
              ]))]),
              _: 1
            })
          ]))
        : (_openBlock(), _createElementBlock(_Fragment, { key: 5 }, [
            _createVNode(_component_VSelect, {
              class: "brushflow-mobile-select",
              disabled: saving.value,
              "model-value": selectedTaskId.value,
              items: tasks.value,
              "item-title": "name",
              "item-value": "id",
              label: "当前任务",
              "hide-details": "",
              "onUpdate:modelValue": selectTask
            }, _createSlots({
              item: _withCtx(({ props: itemProps, item }) => [
                _createVNode(_component_VListItem, _mergeProps(itemProps, {
                  subtitle: item.raw.site_name
                }), {
                  prepend: _withCtx(() => [
                    _createVNode(_component_VIcon, {
                      icon: _unref(taskStateMeta)(item.raw.state).icon,
                      color: _unref(taskStateMeta)(item.raw.state).color
                    }, null, 8, ["icon", "color"])
                  ]),
                  _: 2
                }, 1040, ["subtitle"])
              ]),
              _: 2
            }, [
              (tasks.value.length > 1)
                ? {
                    name: "append",
                    fn: _withCtx(() => [
                      _createVNode(_component_VBtn, {
                        icon: "mdi-arrow-up",
                        size: "small",
                        variant: "text",
                        "aria-label": "上移当前任务",
                        disabled: saving.value || selectedTaskId.value === tasks.value[0]?.id,
                        onClick: _cache[12] || (_cache[12] = _withModifiers($event => (moveTask(selectedTaskId.value, -1)), ["stop"]))
                      }, null, 8, ["disabled"]),
                      _createVNode(_component_VBtn, {
                        icon: "mdi-arrow-down",
                        size: "small",
                        variant: "text",
                        "aria-label": "下移当前任务",
                        disabled: saving.value || selectedTaskId.value === tasks.value.at(-1)?.id,
                        onClick: _cache[13] || (_cache[13] = _withModifiers($event => (moveTask(selectedTaskId.value, 1)), ["stop"]))
                      }, null, 8, ["disabled"])
                    ]),
                    key: "0"
                  }
                : undefined
            ]), 1032, ["disabled", "model-value", "items"]),
            _createElementVNode("div", _hoisted_60, [
              _createVNode(_component_VSheet, {
                tag: "aside",
                class: "brushflow-task-rail"
              }, {
                default: _withCtx(() => [
                  _createElementVNode("div", _hoisted_61, [
                    (_openBlock(true), _createElementBlock(_Fragment, null, _renderList(tasks.value, (task, index) => {
                      return (_openBlock(), _createElementBlock("div", {
                        key: task.id,
                        role: "button",
                        tabindex: "0",
                        draggable: !saving.value,
                        onDragstart: $event => (startTaskDrag($event, task.id)),
                        onDragend: _cache[14] || (_cache[14] = $event => (dragged.value = '')),
                        onDragover: _cache[15] || (_cache[15] = _withModifiers(() => {}, ["prevent"])),
                        onDrop: _withModifiers($event => {sortTasks(dragged.value, task.id); dragged.value = '';}, ["prevent"]),
                        onKeydown: [
                          _withKeys(_withModifiers($event => (selectTask(task.id)), ["self"]), ["enter"]),
                          _withKeys(_withModifiers($event => (selectTask(task.id)), ["self","prevent"]), ["space"])
                        ],
                        class: _normalizeClass(["brushflow-task-item", { 'brushflow-task-item--selected': task.id === selectedTaskId.value }]),
                        "aria-pressed": task.id === selectedTaskId.value,
                        onClick: $event => (selectTask(task.id))
                      }, [
                        _createElementVNode("span", _hoisted_63, [
                          _createVNode(_component_VIcon, {
                            icon: "mdi-drag-vertical",
                            size: "18",
                            class: "task-drag-handle"
                          }),
                          _createElementVNode("strong", {
                            title: task.name
                          }, _toDisplayString(task.name), 9, _hoisted_64),
                          _createVNode(_component_VChip, {
                            size: "x-small",
                            color: _unref(taskStateMeta)(task.state).color
                          }, {
                            default: _withCtx(() => [
                              _createTextVNode(_toDisplayString(_unref(taskStateMeta)(task.state).text), 1)
                            ]),
                            _: 2
                          }, 1032, ["color"])
                        ]),
                        _createElementVNode("div", _hoisted_65, [
                          _createElementVNode("span", {
                            class: "rail-pill rail-accent",
                            title: task.site_name
                          }, _toDisplayString(task.site_name), 9, _hoisted_66),
                          _createElementVNode("span", {
                            class: "rail-pill rail-neutral",
                            title: task.downloader
                          }, _toDisplayString(task.downloader), 9, _hoisted_67)
                        ]),
                        _createElementVNode("div", _hoisted_68, [
                          _createElementVNode("div", _hoisted_69, [
                            _cache[55] || (_cache[55] = _createElementVNode("span", { class: "rail-pill rail-label" }, "在管种子", -1)),
                            _createElementVNode("span", _hoisted_70, _toDisplayString(task.statistic.active || 0) + " 个", 1)
                          ]),
                          _createElementVNode("div", _hoisted_71, [
                            _cache[56] || (_cache[56] = _createElementVNode("span", { class: "rail-pill rail-label" }, "下次运行", -1)),
                            _createElementVNode("span", {
                              class: "rail-pill",
                              title: task.next_run_at ? _unref(formatDateTime)(task.next_run_at) : '暂无计划'
                            }, _toDisplayString(task.next_run_at ? _unref(formatDateTime)(task.next_run_at) : '暂无计划'), 9, _hoisted_72)
                          ])
                        ]),
                        _createElementVNode("div", _hoisted_73, [
                          _createVNode(_component_VBtn, {
                            icon: "mdi-arrow-up",
                            size: "x-small",
                            variant: "text",
                            "aria-label": `上移 ${task.name}`,
                            disabled: saving.value || index === 0,
                            onClick: _withModifiers($event => (moveTask(task.id, -1)), ["stop"])
                          }, null, 8, ["aria-label", "disabled", "onClick"]),
                          _createVNode(_component_VBtn, {
                            icon: "mdi-arrow-down",
                            size: "x-small",
                            variant: "text",
                            "aria-label": `下移 ${task.name}`,
                            disabled: saving.value || index === tasks.value.length - 1,
                            onClick: _withModifiers($event => (moveTask(task.id, 1)), ["stop"])
                          }, null, 8, ["aria-label", "disabled", "onClick"]),
                          _createVNode(_component_VBtn, {
                            icon: "mdi-pencil",
                            size: "x-small",
                            variant: "text",
                            "aria-label": `编辑 ${task.name}`,
                            disabled: saving.value,
                            onClick: _withModifiers($event => (editTaskCard(task.id)), ["stop"])
                          }, null, 8, ["aria-label", "disabled", "onClick"])
                        ])
                      ], 42, _hoisted_62))
                    }), 128))
                  ])
                ]),
                _: 1
              }),
              (selectedTask.value)
                ? (_openBlock(), _createElementBlock("main", _hoisted_74, [
                    _createElementVNode("section", _hoisted_75, [
                      _createElementVNode("div", _hoisted_76, [
                        _createVNode(_component_VAvatar, {
                          color: "primary",
                          variant: "tonal",
                          rounded: "",
                          size: "42"
                        }, {
                          default: _withCtx(() => [
                            _createVNode(_component_VIcon, { icon: "mdi-web" })
                          ]),
                          _: 1
                        }),
                        _createElementVNode("div", null, [
                          _createElementVNode("div", _hoisted_77, [
                            _createElementVNode("h2", null, _toDisplayString(selectedTask.value.name), 1),
                            _createVNode(_component_VChip, {
                              color: selectedState.value.color,
                              size: "small",
                              variant: "tonal",
                              "prepend-icon": selectedState.value.icon
                            }, {
                              default: _withCtx(() => [
                                _createTextVNode(_toDisplayString(selectedState.value.text), 1)
                              ]),
                              _: 1
                            }, 8, ["color", "prepend-icon"])
                          ]),
                          _createElementVNode("p", null, _toDisplayString(selectedTask.value.site_name) + " · 最近 " + _toDisplayString(selectedTask.value.last_run ? _unref(formatDateTime)(selectedTask.value.last_run.started_at) : '尚未运行') + " · 下次 " + _toDisplayString(selectedTask.value.next_run_at ? _unref(formatDateTime)(selectedTask.value.next_run_at) : '暂无计划'), 1)
                        ])
                      ]),
                      _createElementVNode("div", _hoisted_78, [
                        _createVNode(_component_VTooltip, { text: "立即刷新" }, {
                          activator: _withCtx(({ props: tipProps }) => [
                            _createVNode(_component_VBtn, _mergeProps(tipProps, {
                              icon: "mdi-sync",
                              variant: "text",
                              loading: selectedTask.value.operation === 'brush',
                              onClick: _cache[16] || (_cache[16] = $event => (runOperation('brush')))
                            }), null, 16, ["loading"])
                          ]),
                          _: 1
                        }),
                        _createVNode(_component_VTooltip, { text: "只读检查，不暂停、重试或移除种子" }, {
                          activator: _withCtx(({ props: tipProps }) => [
                            _createVNode(_component_VBtn, _mergeProps(tipProps, {
                              icon: "mdi-progress-check",
                              variant: "text",
                              loading: selectedTask.value.operation === 'check',
                              onClick: _cache[17] || (_cache[17] = $event => (runOperation('check')))
                            }), null, 16, ["loading"])
                          ]),
                          _: 1
                        }),
                        _createVNode(_component_VTooltip, {
                          text: selectedTask.value.enabled ? '暂停任务' : '启用任务'
                        }, {
                          activator: _withCtx(({ props: tipProps }) => [
                            _createVNode(_component_VBtn, _mergeProps(tipProps, {
                              icon: selectedTask.value.enabled ? 'mdi-pause' : 'mdi-play',
                              variant: "text",
                              onClick: toggleSelectedTask
                            }), null, 16, ["icon"])
                          ]),
                          _: 1
                        }, 8, ["text"]),
                        _createVNode(_component_VTooltip, { text: "编辑任务" }, {
                          activator: _withCtx(({ props: tipProps }) => [
                            _createVNode(_component_VBtn, _mergeProps(tipProps, {
                              icon: "mdi-pencil-outline",
                              variant: "text",
                              "aria-label": "编辑当前任务",
                              disabled: saving.value || taskLoading.value || taskConfig.value.id !== selectedTaskId.value,
                              onClick: openEditTask
                            }), null, 16, ["disabled"])
                          ]),
                          _: 1
                        })
                      ])
                    ]),
                    _createVNode(_component_VTabs, {
                      modelValue: activeTab.value,
                      "onUpdate:modelValue": _cache[18] || (_cache[18] = $event => ((activeTab).value = $event)),
                      color: "primary",
                      class: "brushflow-tabs"
                    }, {
                      default: _withCtx(() => [
                        _createVNode(_component_VTab, { value: "overview" }, {
                          default: _withCtx(() => [...(_cache[57] || (_cache[57] = [
                            _createTextVNode("任务概览", -1)
                          ]))]),
                          _: 1
                        }),
                        _createVNode(_component_VTab, { value: "diagnostics" }, {
                          default: _withCtx(() => [...(_cache[58] || (_cache[58] = [
                            _createTextVNode("运行诊断", -1)
                          ]))]),
                          _: 1
                        }),
                        _createVNode(_component_VTab, { value: "config" }, {
                          default: _withCtx(() => [...(_cache[59] || (_cache[59] = [
                            _createTextVNode("任务配置", -1)
                          ]))]),
                          _: 1
                        })
                      ]),
                      _: 1
                    }, 8, ["modelValue"]),
                    _createVNode(_component_VDivider),
                    _createVNode(_component_VWindow, {
                      modelValue: activeTab.value,
                      "onUpdate:modelValue": _cache[22] || (_cache[22] = $event => ((activeTab).value = $event)),
                      touch: false,
                      class: "brushflow-window"
                    }, {
                      default: _withCtx(() => [
                        _createVNode(_component_VWindowItem, { value: "overview" }, {
                          default: _withCtx(() => [
                            _createElementVNode("div", _hoisted_79, [
                              _createVNode(_component_VSheet, { class: "brushflow-stat app-surface-static" }, {
                                default: _withCtx(() => [
                                  _cache[60] || (_cache[60] = _createElementVNode("span", null, "活跃种子", -1)),
                                  _createElementVNode("strong", null, _toDisplayString(selectedTask.value.statistic.active || 0), 1),
                                  _createElementVNode("small", null, _toDisplayString(selectedTask.value.statistic.unarchived || 0) + " 个待归档", 1)
                                ]),
                                _: 1
                              }),
                              _createVNode(_component_VSheet, { class: "brushflow-stat app-surface-static" }, {
                                default: _withCtx(() => [
                                  _cache[61] || (_cache[61] = _createElementVNode("span", null, "累计上传 / 下载", -1)),
                                  _createElementVNode("strong", null, _toDisplayString(_unref(formatBytes)(selectedTask.value.statistic.uploaded)) + " / " + _toDisplayString(_unref(formatBytes)(selectedTask.value.statistic.downloaded)), 1),
                                  _cache[62] || (_cache[62] = _createElementVNode("small", null, "当前任务累计", -1))
                                ]),
                                _: 1
                              }),
                              _createVNode(_component_VSheet, { class: "brushflow-stat app-surface-static" }, {
                                default: _withCtx(() => [
                                  _cache[63] || (_cache[63] = _createElementVNode("span", null, "当前做种", -1)),
                                  _createElementVNode("strong", null, _toDisplayString(_unref(formatBytes)(selectedTask.value.seeding_size)), 1),
                                  _createElementVNode("small", null, _toDisplayString(taskConfig.value.disksize ? `上限 ${taskConfig.value.disksize} GiB` : '未设置体积上限'), 1),
                                  (taskConfig.value.disksize)
                                    ? (_openBlock(), _createBlock(_component_VProgressLinear, {
                                        key: 0,
                                        "model-value": seedingPercent.value,
                                        height: "4",
                                        color: "primary"
                                      }, null, 8, ["model-value"]))
                                    : _createCommentVNode("", true)
                                ]),
                                _: 1
                              }),
                              _createVNode(_component_VSheet, { class: "brushflow-stat app-surface-static" }, {
                                default: _withCtx(() => [
                                  _createElementVNode("span", null, _toDisplayString(taskConfig.value.site_ratio_control ? '站点分享率' : '最近刷新'), 1),
                                  _createElementVNode("strong", null, _toDisplayString(taskConfig.value.site_ratio_control ? formatSiteRatio(selectedTask.value.site_ratio) : latestBrushRun.value ? `${latestBrushRun.value.added_count || 0} / ${latestBrushRun.value.source_count || 0}` : '-'), 1),
                                  (taskConfig.value.site_ratio_control)
                                    ? (_openBlock(), _createElementBlock("small", _hoisted_80, _toDisplayString(selectedTask.value.site_ratio?.available ? `目标 ${Number(taskConfig.value.site_ratio_target || 0).toFixed(2)}` : '暂无站点统计数据'), 1))
                                    : (_openBlock(), _createElementBlock("small", _hoisted_81, "新增 / 候选"))
                                ]),
                                _: 1
                              })
                            ]),
                            _createElementVNode("div", _hoisted_82, [
                              _createVNode(_component_VSheet, {
                                tag: "section",
                                class: "brushflow-panel app-surface-static"
                              }, {
                                default: _withCtx(() => [
                                  _createElementVNode("header", _hoisted_83, [
                                    _cache[64] || (_cache[64] = _createElementVNode("div", null, [
                                      _createElementVNode("div", { class: "text-subtitle-1 font-weight-medium" }, "运行状态"),
                                      _createElementVNode("div", { class: "text-body-2 text-medium-emphasis" }, "当前任务调度与核心策略")
                                    ], -1)),
                                    _createVNode(_component_VChip, {
                                      color: selectedState.value.color,
                                      size: "small",
                                      variant: "tonal"
                                    }, {
                                      default: _withCtx(() => [
                                        _createTextVNode(_toDisplayString(selectedState.value.text), 1)
                                      ]),
                                      _: 1
                                    }, 8, ["color"])
                                  ]),
                                  _createElementVNode("dl", _hoisted_84, [
                                    _createElementVNode("div", null, [
                                      _cache[65] || (_cache[65] = _createElementVNode("dt", null, "刷新周期", -1)),
                                      _createElementVNode("dd", null, _toDisplayString(taskConfig.value.cron || `每 ${selectedTask.value.brush_interval} 分钟`), 1)
                                    ]),
                                    _createElementVNode("div", null, [
                                      _cache[66] || (_cache[66] = _createElementVNode("dt", null, "检查周期", -1)),
                                      _createElementVNode("dd", null, "每 " + _toDisplayString(selectedTask.value.check_interval) + " 分钟", 1)
                                    ]),
                                    _createElementVNode("div", null, [
                                      _cache[67] || (_cache[67] = _createElementVNode("dt", null, "开启时段", -1)),
                                      _createElementVNode("dd", null, _toDisplayString(taskConfig.value.active_time_range || '全天'), 1)
                                    ]),
                                    (taskConfig.value.site_ratio_control)
                                      ? (_openBlock(), _createElementBlock("div", _hoisted_85, [
                                          _cache[68] || (_cache[68] = _createElementVNode("dt", null, "站点分享率", -1)),
                                          _createElementVNode("dd", null, _toDisplayString(formatSiteRatio(selectedTask.value.site_ratio)) + " / " + _toDisplayString(Number(taskConfig.value.site_ratio_target || 0).toFixed(2)), 1)
                                        ]))
                                      : _createCommentVNode("", true),
                                    _createElementVNode("div", null, [
                                      _cache[69] || (_cache[69] = _createElementVNode("dt", null, "选种来源", -1)),
                                      _createElementVNode("dd", null, _toDisplayString(taskConfig.value.rss_support ? 'RSS' : '站点列表页'), 1)
                                    ]),
                                    _createElementVNode("div", null, [
                                      _cache[70] || (_cache[70] = _createElementVNode("dt", null, "促销要求", -1)),
                                      _createElementVNode("dd", null, _toDisplayString(taskConfig.value.freeleech === '2xfree' ? '2X 免费' : taskConfig.value.freeleech === 'free' ? '免费' : '全部'), 1)
                                    ]),
                                    _createElementVNode("div", null, [
                                      _cache[71] || (_cache[71] = _createElementVNode("dt", null, "删种策略", -1)),
                                      _createElementVNode("dd", null, [
                                        _createVNode(PolicyText, {
                                          short: taskPolicyShort.value,
                                          full: taskDeletePolicy.value
                                        }, null, 8, ["short", "full"])
                                      ])
                                    ])
                                  ])
                                ]),
                                _: 1
                              }),
                              _createVNode(_component_VSheet, {
                                tag: "section",
                                class: "brushflow-panel app-surface-static"
                              }, {
                                default: _withCtx(() => [
                                  _createElementVNode("header", _hoisted_86, [
                                    _createElementVNode("div", null, [
                                      _cache[72] || (_cache[72] = _createElementVNode("div", { class: "text-subtitle-1 font-weight-medium" }, "最近一次刷新", -1)),
                                      _createElementVNode("div", _hoisted_87, _toDisplayString(latestBrushRun.value ? `${_unref(formatDateTime)(latestBrushRun.value.started_at)} · ${_unref(formatDuration)(latestBrushRun.value.started_at, latestBrushRun.value.finished_at)}` : '暂无运行记录'), 1)
                                    ]),
                                    (latestBrushRun.value)
                                      ? (_openBlock(), _createBlock(_component_VChip, {
                                          key: 0,
                                          color: latestBrushRun.value.success === false ? 'error' : 'success',
                                          size: "small",
                                          variant: "tonal"
                                        }, {
                                          default: _withCtx(() => [
                                            _createTextVNode(_toDisplayString(latestBrushRun.value.success === false ? '失败' : '完成'), 1)
                                          ]),
                                          _: 1
                                        }, 8, ["color"]))
                                      : _createCommentVNode("", true)
                                  ]),
                                  _createElementVNode("div", _hoisted_88, [
                                    _createElementVNode("div", null, [
                                      _cache[73] || (_cache[73] = _createElementVNode("span", null, "站点候选", -1)),
                                      _createElementVNode("strong", null, _toDisplayString(latestBrushRun.value?.source_count || 0), 1)
                                    ]),
                                    _createElementVNode("div", null, [
                                      _cache[74] || (_cache[74] = _createElementVNode("span", null, "规则过滤", -1)),
                                      _createElementVNode("strong", null, _toDisplayString(latestBrushRun.value?.filtered_count || 0), 1)
                                    ]),
                                    _createElementVNode("div", null, [
                                      _cache[75] || (_cache[75] = _createElementVNode("span", null, "新增下载", -1)),
                                      _createElementVNode("strong", null, _toDisplayString(latestBrushRun.value?.added_count || 0), 1)
                                    ])
                                  ]),
                                  (latestBrushRun.value?.error)
                                    ? (_openBlock(), _createBlock(_component_VAlert, {
                                        key: 0,
                                        type: "error",
                                        variant: "tonal",
                                        density: "compact"
                                      }, {
                                        default: _withCtx(() => [
                                          _createTextVNode(_toDisplayString(latestBrushRun.value.error), 1)
                                        ]),
                                        _: 1
                                      }))
                                    : _createCommentVNode("", true),
                                  _createVNode(_component_VBtn, {
                                    variant: "text",
                                    color: "primary",
                                    "append-icon": "mdi-arrow-right",
                                    onClick: _cache[19] || (_cache[19] = $event => (activeTab.value = 'diagnostics'))
                                  }, {
                                    default: _withCtx(() => [...(_cache[76] || (_cache[76] = [
                                      _createTextVNode(" 查看运行诊断 ", -1)
                                    ]))]),
                                    _: 1
                                  })
                                ]),
                                _: 1
                              })
                            ]),
                            _createVNode(_component_VSheet, {
                              tag: "section",
                              class: "brushflow-panel brushflow-torrents app-surface-static"
                            }, {
                              default: _withCtx(() => [
                                _createElementVNode("header", _hoisted_89, [
                                  _createElementVNode("div", null, [
                                    _createElementVNode("div", _hoisted_90, [
                                      _cache[77] || (_cache[77] = _createElementVNode("span", { class: "text-subtitle-1 font-weight-medium" }, "托管种子", -1)),
                                      _createVNode(_component_VChip, {
                                        size: "x-small",
                                        variant: "tonal"
                                      }, {
                                        default: _withCtx(() => [
                                          _createTextVNode(_toDisplayString(torrentData.value.total), 1)
                                        ]),
                                        _: 1
                                      })
                                    ]),
                                    _cache[78] || (_cache[78] = _createElementVNode("div", { class: "text-body-2 text-medium-emphasis" }, "当前任务独立记录", -1))
                                  ]),
                                  _createVNode(_component_VBtnToggle, {
                                    "model-value": torrentState.value,
                                    mandatory: "",
                                    color: "primary",
                                    density: "compact",
                                    "onUpdate:modelValue": changeTorrentState
                                  }, {
                                    default: _withCtx(() => [
                                      _createVNode(_component_VBtn, { value: "active" }, {
                                        default: _withCtx(() => [...(_cache[79] || (_cache[79] = [
                                          _createTextVNode("活跃", -1)
                                        ]))]),
                                        _: 1
                                      }),
                                      _createVNode(_component_VBtn, { value: "deleted" }, {
                                        default: _withCtx(() => [...(_cache[80] || (_cache[80] = [
                                          _createTextVNode("已删除", -1)
                                        ]))]),
                                        _: 1
                                      }),
                                      _createVNode(_component_VBtn, { value: "all" }, {
                                        default: _withCtx(() => [...(_cache[81] || (_cache[81] = [
                                          _createTextVNode("全部", -1)
                                        ]))]),
                                        _: 1
                                      })
                                    ]),
                                    _: 1
                                  }, 8, ["model-value"])
                                ]),
                                _createVNode(_component_VDataTable, {
                                  class: "brushflow-torrent-table",
                                  headers: torrentHeaders,
                                  items: torrentData.value.items,
                                  loading: taskLoading.value,
                                  "items-per-page": -1,
                                  "hide-default-footer": "",
                                  density: "comfortable"
                                }, {
                                  "item.title": _withCtx(({ item }) => [
                                    _createElementVNode("div", _hoisted_91, [
                                      _createElementVNode("strong", null, _toDisplayString(item.title || '未知种子'), 1),
                                      _createElementVNode("span", null, _toDisplayString(item.site_name) + " · " + _toDisplayString(_unref(formatDateTime)((item.time || 0) * 1000)), 1)
                                    ])
                                  ]),
                                  "item.status": _withCtx(({ item }) => [
                                    _createVNode(_component_VChip, {
                                      size: "small",
                                      color: item.deleted ? 'secondary' : _unref(torrentProgress)(item) >= 100 ? 'success' : 'info',
                                      variant: "tonal"
                                    }, {
                                      default: _withCtx(() => [
                                        _createTextVNode(_toDisplayString(_unref(torrentStateText)(item)), 1)
                                      ]),
                                      _: 2
                                    }, 1032, ["color"])
                                  ]),
                                  "item.size": _withCtx(({ item }) => [
                                    _createTextVNode(_toDisplayString(_unref(formatBytes)(item.size)), 1)
                                  ]),
                                  "item.uploaded": _withCtx(({ item }) => [
                                    _createTextVNode(_toDisplayString(_unref(formatBytes)(item.uploaded)), 1)
                                  ]),
                                  "item.ratio": _withCtx(({ item }) => [
                                    _createTextVNode(_toDisplayString(Number(item.ratio || 0).toFixed(2)), 1)
                                  ]),
                                  "item.policy": _withCtx(({ item }) => [
                                    _createVNode(PolicyText, {
                                      short: torrentPolicyShort(item),
                                      full: torrentPolicy(item)
                                    }, null, 8, ["short", "full"])
                                  ]),
                                  "no-data": _withCtx(() => [...(_cache[82] || (_cache[82] = [
                                    _createElementVNode("div", { class: "brushflow-table-empty" }, "当前筛选下没有种子记录", -1)
                                  ]))]),
                                  _: 1
                                }, 8, ["items", "loading"]),
                                _createElementVNode("div", _hoisted_92, [
                                  (_openBlock(true), _createElementBlock(_Fragment, null, _renderList(torrentData.value.items, (item) => {
                                    return (_openBlock(), _createElementBlock("article", {
                                      key: `${item.task_id}-${item.title}-${item.time}`,
                                      class: "brushflow-mobile-torrent"
                                    }, [
                                      _createElementVNode("div", _hoisted_93, [
                                        _createElementVNode("strong", null, _toDisplayString(item.title || '未知种子'), 1),
                                        _createVNode(_component_VChip, {
                                          size: "x-small",
                                          variant: "tonal"
                                        }, {
                                          default: _withCtx(() => [
                                            _createTextVNode(_toDisplayString(_unref(torrentStateText)(item)), 1)
                                          ]),
                                          _: 2
                                        }, 1024)
                                      ]),
                                      _createElementVNode("div", _hoisted_94, [
                                        _createElementVNode("span", null, _toDisplayString(_unref(formatBytes)(item.size)), 1),
                                        _createElementVNode("span", null, "上传 " + _toDisplayString(_unref(formatBytes)(item.uploaded)), 1),
                                        _createElementVNode("span", null, "分享率 " + _toDisplayString(Number(item.ratio || 0).toFixed(2)), 1)
                                      ]),
                                      _createElementVNode("div", _hoisted_95, [
                                        _createVNode(PolicyText, {
                                          short: torrentPolicyShort(item),
                                          full: torrentPolicy(item)
                                        }, null, 8, ["short", "full"])
                                      ])
                                    ]))
                                  }), 128)),
                                  (!torrentData.value.items.length)
                                    ? (_openBlock(), _createElementBlock("div", _hoisted_96, "当前筛选下没有种子记录"))
                                    : _createCommentVNode("", true)
                                ]),
                                (totalTorrentPages.value > 1)
                                  ? (_openBlock(), _createBlock(_component_VPagination, {
                                      key: 0,
                                      "model-value": torrentPage.value,
                                      length: totalTorrentPages.value,
                                      "total-visible": 5,
                                      density: "comfortable",
                                      "onUpdate:modelValue": changeTorrentPage
                                    }, null, 8, ["model-value", "length"]))
                                  : _createCommentVNode("", true)
                              ]),
                              _: 1
                            })
                          ]),
                          _: 1
                        }),
                        _createVNode(_component_VWindowItem, { value: "diagnostics" }, {
                          default: _withCtx(() => [
                            _createElementVNode("div", _hoisted_97, [
                              _createElementVNode("div", null, [
                                _createElementVNode("div", _hoisted_98, _toDisplayString(latestBrushRun.value ? `刷流刷新 #${latestBrushRun.value.id.slice(0, 8)}` : '暂无刷流刷新记录'), 1),
                                _createElementVNode("div", _hoisted_99, _toDisplayString(latestBrushRun.value ? `${_unref(formatDateTime)(latestBrushRun.value.started_at)} · ${_unref(formatDuration)(latestBrushRun.value.started_at, latestBrushRun.value.finished_at)}` : '执行一次任务后将显示筛选流水线和过滤原因'), 1)
                              ]),
                              (latestBrushRun.value)
                                ? (_openBlock(), _createBlock(_component_VChip, {
                                    key: 0,
                                    color: latestBrushRun.value.success === false ? 'error' : 'success',
                                    variant: "tonal"
                                  }, {
                                    default: _withCtx(() => [
                                      _createTextVNode(_toDisplayString(latestBrushRun.value.success === false ? '失败' : '完成'), 1)
                                    ]),
                                    _: 1
                                  }, 8, ["color"]))
                                : _createCommentVNode("", true)
                            ]),
                            _createElementVNode("div", _hoisted_100, [
                              _createVNode(_component_VSheet, {
                                tag: "section",
                                class: "brushflow-panel app-surface-static"
                              }, {
                                default: _withCtx(() => [
                                  _cache[83] || (_cache[83] = _createElementVNode("header", { class: "brushflow-panel__head" }, [
                                    _createElementVNode("div", null, [
                                      _createElementVNode("div", { class: "text-subtitle-1 font-weight-medium" }, "选种流水线"),
                                      _createElementVNode("div", { class: "text-body-2 text-medium-emphasis" }, "本轮候选在各阶段的剩余数量")
                                    ])
                                  ], -1)),
                                  _createElementVNode("ol", _hoisted_101, [
                                    (_openBlock(true), _createElementBlock(_Fragment, null, _renderList(pipelineStages.value, (stage, index) => {
                                      return (_openBlock(), _createElementBlock("li", {
                                        key: stage.title
                                      }, [
                                        _createElementVNode("span", _hoisted_102, _toDisplayString(index + 1), 1),
                                        _createElementVNode("div", null, [
                                          _createElementVNode("strong", null, _toDisplayString(stage.title), 1),
                                          _createElementVNode("span", null, _toDisplayString(stage.detail), 1)
                                        ]),
                                        _createVNode(_component_VChip, {
                                          size: "small",
                                          variant: "tonal"
                                        }, {
                                          default: _withCtx(() => [
                                            _createTextVNode(_toDisplayString(stage.count), 1)
                                          ]),
                                          _: 2
                                        }, 1024)
                                      ]))
                                    }), 128))
                                  ])
                                ]),
                                _: 1
                              }),
                              _createVNode(_component_VSheet, {
                                tag: "section",
                                class: "brushflow-panel app-surface-static"
                              }, {
                                default: _withCtx(() => [
                                  _cache[84] || (_cache[84] = _createElementVNode("header", { class: "brushflow-panel__head" }, [
                                    _createElementVNode("div", null, [
                                      _createElementVNode("div", { class: "text-subtitle-1 font-weight-medium" }, "过滤原因"),
                                      _createElementVNode("div", { class: "text-body-2 text-medium-emphasis" }, "本轮未进入下载器的候选分布")
                                    ])
                                  ], -1)),
                                  (reasonEntries.value.length)
                                    ? (_openBlock(), _createElementBlock("div", _hoisted_103, [
                                        (_openBlock(true), _createElementBlock(_Fragment, null, _renderList(reasonEntries.value, (item) => {
                                          return (_openBlock(), _createElementBlock("div", {
                                            key: item.label,
                                            class: "brushflow-reason"
                                          }, [
                                            _createElementVNode("div", null, [
                                              _createElementVNode("span", null, _toDisplayString(item.label), 1),
                                              _createElementVNode("strong", null, _toDisplayString(item.count), 1)
                                            ]),
                                            _createElementVNode("span", _hoisted_104, [
                                              _createElementVNode("i", {
                                                style: _normalizeStyle({ width: `${(item.count / maxReasonCount.value) * 100}%` })
                                              }, null, 4)
                                            ])
                                          ]))
                                        }), 128))
                                      ]))
                                    : (_openBlock(), _createElementBlock("div", _hoisted_105, "本轮没有记录过滤原因"))
                                ]),
                                _: 1
                              })
                            ]),
                            _createVNode(_component_VSheet, {
                              tag: "section",
                              class: "brushflow-panel app-surface-static"
                            }, {
                              default: _withCtx(() => [
                                _cache[85] || (_cache[85] = _createElementVNode("header", { class: "brushflow-panel__head" }, [
                                  _createElementVNode("div", null, [
                                    _createElementVNode("div", { class: "text-subtitle-1 font-weight-medium" }, "最近事件"),
                                    _createElementVNode("div", { class: "text-body-2 text-medium-emphasis" }, "刷流刷新与种子检查独立记录")
                                  ])
                                ], -1)),
                                _createElementVNode("div", _hoisted_106, [
                                  (_openBlock(true), _createElementBlock(_Fragment, null, _renderList(taskRuns.value, (run) => {
                                    return (_openBlock(), _createElementBlock("article", {
                                      key: run.id
                                    }, [
                                      _createVNode(_component_VIcon, {
                                        icon: run.success === false ? 'mdi-alert-circle-outline' : run.kind === 'brush' ? 'mdi-sync' : 'mdi-progress-check',
                                        color: run.success === false ? 'error' : run.kind === 'brush' ? 'primary' : 'info'
                                      }, null, 8, ["icon", "color"]),
                                      _createElementVNode("div", null, [
                                        _createElementVNode("strong", null, _toDisplayString(run.kind === 'brush' ? '刷流刷新' : run.preview ? '检查预览' : '种子检查'), 1),
                                        _createElementVNode("span", null, _toDisplayString(_unref(formatDateTime)(run.started_at)) + " · " + _toDisplayString(_unref(formatDuration)(run.started_at, run.finished_at)) + " · " + _toDisplayString(run.kind === 'brush' ? `新增 ${run.added_count || 0}，过滤 ${run.filtered_count || 0}` : `活跃 ${run.active_count || 0}，删除 ${run.deleted_count || 0}`), 1),
                                        (run.admission)
                                          ? (_openBlock(), _createElementBlock("span", {
                                              key: 0,
                                              class: _normalizeClass({ 'text-warning': ['files_held', 'verification_failed'].includes(run.admission.status) })
                                            }, _toDisplayString(_unref(admissionText)(run.admission)), 3))
                                          : _createCommentVNode("", true),
                                        (run.error)
                                          ? (_openBlock(), _createElementBlock("span", _hoisted_107, _toDisplayString(run.error), 1))
                                          : _createCommentVNode("", true)
                                      ])
                                    ]))
                                  }), 128)),
                                  (!taskRuns.value.length)
                                    ? (_openBlock(), _createElementBlock("div", _hoisted_108, "暂无运行事件"))
                                    : _createCommentVNode("", true)
                                ])
                              ]),
                              _: 1
                            })
                          ]),
                          _: 1
                        }),
                        _createVNode(_component_VWindowItem, { value: "config" }, {
                          default: _withCtx(() => [
                            _createElementVNode("div", _hoisted_109, [
                              _createVNode(_component_VSheet, {
                                tag: "section",
                                class: "brushflow-panel app-surface-static"
                              }, {
                                default: _withCtx(() => [
                                  _cache[99] || (_cache[99] = _createElementVNode("header", { class: "brushflow-panel__head" }, [
                                    _createElementVNode("div", null, [
                                      _createElementVNode("div", { class: "text-subtitle-1 font-weight-medium" }, "任务规则"),
                                      _createElementVNode("div", { class: "text-body-2 text-medium-emphasis" }, "当前服务端生效配置")
                                    ])
                                  ], -1)),
                                  _createElementVNode("dl", _hoisted_110, [
                                    _createElementVNode("div", null, [
                                      _cache[86] || (_cache[86] = _createElementVNode("dt", null, "任务状态", -1)),
                                      _createElementVNode("dd", null, _toDisplayString(selectedTask.value.enabled ? '启用' : '暂停'), 1)
                                    ]),
                                    _createElementVNode("div", null, [
                                      _cache[87] || (_cache[87] = _createElementVNode("dt", null, "通知", -1)),
                                      _createElementVNode("dd", null, _toDisplayString(taskConfig.value.notify ? '发送' : '关闭'), 1)
                                    ]),
                                    _createElementVNode("div", null, [
                                      _cache[88] || (_cache[88] = _createElementVNode("dt", null, "站点", -1)),
                                      _createElementVNode("dd", null, _toDisplayString(selectedTask.value.site_name), 1)
                                    ]),
                                    _createElementVNode("div", null, [
                                      _cache[89] || (_cache[89] = _createElementVNode("dt", null, "下载器", -1)),
                                      _createElementVNode("dd", null, _toDisplayString(selectedTask.value.downloader), 1)
                                    ]),
                                    _createElementVNode("div", null, [
                                      _cache[90] || (_cache[90] = _createElementVNode("dt", null, "种子大小", -1)),
                                      _createElementVNode("dd", null, _toDisplayString(taskConfig.value.size || '不限'), 1)
                                    ]),
                                    _createElementVNode("div", null, [
                                      _cache[91] || (_cache[91] = _createElementVNode("dt", null, "做种人数", -1)),
                                      _createElementVNode("dd", null, _toDisplayString(taskConfig.value.seeder || '不限'), 1)
                                    ]),
                                    _createElementVNode("div", null, [
                                      _cache[92] || (_cache[92] = _createElementVNode("dt", null, "发布时间", -1)),
                                      _createElementVNode("dd", null, _toDisplayString(taskConfig.value.pubtime ? `${taskConfig.value.pubtime} 分钟` : '不限'), 1)
                                    ]),
                                    _createElementVNode("div", null, [
                                      _cache[93] || (_cache[93] = _createElementVNode("dt", null, "排除 H&R", -1)),
                                      _createElementVNode("dd", null, _toDisplayString(taskConfig.value.hr === 'yes' ? '是' : '否'), 1)
                                    ]),
                                    _createElementVNode("div", null, [
                                      _cache[94] || (_cache[94] = _createElementVNode("dt", null, "包含规则", -1)),
                                      _createElementVNode("dd", null, _toDisplayString(taskConfig.value.include || '无'), 1)
                                    ]),
                                    _createElementVNode("div", null, [
                                      _cache[95] || (_cache[95] = _createElementVNode("dt", null, "排除规则", -1)),
                                      _createElementVNode("dd", null, _toDisplayString(taskConfig.value.exclude || '无'), 1)
                                    ]),
                                    _createElementVNode("div", null, [
                                      _cache[96] || (_cache[96] = _createElementVNode("dt", null, "保种上限", -1)),
                                      _createElementVNode("dd", null, _toDisplayString(taskConfig.value.disksize ? `${taskConfig.value.disksize} GiB` : '不限'), 1)
                                    ]),
                                    _createElementVNode("div", null, [
                                      _cache[97] || (_cache[97] = _createElementVNode("dt", null, "目标分享率", -1)),
                                      _createElementVNode("dd", null, _toDisplayString(taskConfig.value.site_ratio_control ? Number(taskConfig.value.site_ratio_target || 0).toFixed(2) : '关闭'), 1)
                                    ]),
                                    _createElementVNode("div", null, [
                                      _cache[98] || (_cache[98] = _createElementVNode("dt", null, "归档天数", -1)),
                                      _createElementVNode("dd", null, _toDisplayString(taskConfig.value.auto_archive_days || '不自动归档'), 1)
                                    ])
                                  ])
                                ]),
                                _: 1
                              }),
                              _createVNode(_component_VSheet, {
                                tag: "section",
                                class: "brushflow-panel app-surface-static"
                              }, {
                                default: _withCtx(() => [
                                  _cache[106] || (_cache[106] = _createElementVNode("header", { class: "brushflow-panel__head" }, [
                                    _createElementVNode("div", null, [
                                      _createElementVNode("div", { class: "text-subtitle-1 font-weight-medium" }, "任务数据"),
                                      _createElementVNode("div", { class: "text-body-2 text-medium-emphasis" }, "以下操作只影响当前任务")
                                    ])
                                  ], -1)),
                                  _createElementVNode("div", _hoisted_111, [
                                    _createElementVNode("div", null, [
                                      _cache[101] || (_cache[101] = _createElementVNode("strong", null, "清除统计与记录", -1)),
                                      _cache[102] || (_cache[102] = _createElementVNode("span", null, "下载器中的任务标签种子会在下次检查时重新纳入", -1)),
                                      _createVNode(_component_VBtn, {
                                        color: "warning",
                                        variant: "tonal",
                                        "prepend-icon": "mdi-eraser",
                                        onClick: _cache[20] || (_cache[20] = $event => (clearDialog.value = true))
                                      }, {
                                        default: _withCtx(() => [...(_cache[100] || (_cache[100] = [
                                          _createTextVNode("清除数据", -1)
                                        ]))]),
                                        _: 1
                                      })
                                    ]),
                                    _createVNode(_component_VDivider),
                                    _createElementVNode("div", null, [
                                      _cache[104] || (_cache[104] = _createElementVNode("strong", null, "删除任务", -1)),
                                      _cache[105] || (_cache[105] = _createElementVNode("span", null, "存在活跃种子时后端会拒绝删除，避免留下失管任务", -1)),
                                      _createVNode(_component_VBtn, {
                                        color: "error",
                                        variant: "tonal",
                                        "prepend-icon": "mdi-delete-outline",
                                        onClick: _cache[21] || (_cache[21] = $event => (deleteDialog.value = true))
                                      }, {
                                        default: _withCtx(() => [...(_cache[103] || (_cache[103] = [
                                          _createTextVNode("删除任务", -1)
                                        ]))]),
                                        _: 1
                                      })
                                    ])
                                  ])
                                ]),
                                _: 1
                              })
                            ])
                          ]),
                          _: 1
                        })
                      ]),
                      _: 1
                    }, 8, ["modelValue"])
                  ]))
                : _createCommentVNode("", true)
            ])
          ], 64)),
    _createVNode(GlobalDeletePolicy, {
      modelValue: settingsOpen.value,
      "onUpdate:modelValue": _cache[23] || (_cache[23] = $event => ((settingsOpen).value = $event)),
      draft: status.value,
      "save-error": settingsError.value,
      "initial-tab": settingsTab.value,
      saving: saving.value,
      onSave: saveSettings
    }, null, 8, ["modelValue", "draft", "save-error", "initial-tab", "saving"]),
    _createVNode(TaskEditorDialog, {
      modelValue: editorOpen.value,
      "onUpdate:modelValue": _cache[24] || (_cache[24] = $event => ((editorOpen).value = $event)),
      task: editorTask.value,
      sites: status.value.options.sites,
      downloaders: status.value.options.downloaders,
      "global-dynamic-delete": Boolean(status.value.global_proxy_delete),
      "global-settings": status.value,
      onOpenGlobal: openSettings,
      saving: saving.value,
      onSave: saveTask
    }, null, 8, ["modelValue", "task", "sites", "downloaders", "global-dynamic-delete", "global-settings", "saving"]),
    _createVNode(_component_VDialog, {
      modelValue: deleteDialog.value,
      "onUpdate:modelValue": _cache[26] || (_cache[26] = $event => ((deleteDialog).value = $event)),
      "max-width": "28rem"
    }, {
      default: _withCtx(() => [
        _createVNode(_component_VCard, { title: "删除刷流任务" }, {
          default: _withCtx(() => [
            _createVNode(_component_VCardText, null, {
              default: _withCtx(() => [
                _createTextVNode("确认删除“" + _toDisplayString(selectedTask.value?.name) + "”？存在活跃种子时不会执行删除。", 1)
              ]),
              _: 1
            }),
            _createVNode(_component_VCardActions, null, {
              default: _withCtx(() => [
                _createVNode(_component_VSpacer),
                _createVNode(_component_VBtn, {
                  variant: "text",
                  onClick: _cache[25] || (_cache[25] = $event => (deleteDialog.value = false))
                }, {
                  default: _withCtx(() => [...(_cache[107] || (_cache[107] = [
                    _createTextVNode("取消", -1)
                  ]))]),
                  _: 1
                }),
                _createVNode(_component_VBtn, {
                  color: "error",
                  variant: "flat",
                  loading: saving.value,
                  onClick: confirmDeleteTask
                }, {
                  default: _withCtx(() => [...(_cache[108] || (_cache[108] = [
                    _createTextVNode("删除", -1)
                  ]))]),
                  _: 1
                }, 8, ["loading"])
              ]),
              _: 1
            })
          ]),
          _: 1
        })
      ]),
      _: 1
    }, 8, ["modelValue"]),
    _createVNode(_component_VDialog, {
      modelValue: clearDialog.value,
      "onUpdate:modelValue": _cache[28] || (_cache[28] = $event => ((clearDialog).value = $event)),
      "max-width": "28rem"
    }, {
      default: _withCtx(() => [
        _createVNode(_component_VCard, { title: "清除任务数据" }, {
          default: _withCtx(() => [
            _createVNode(_component_VCardText, null, {
              default: _withCtx(() => [...(_cache[109] || (_cache[109] = [
                _createTextVNode("将清除当前任务的统计、运行诊断、托管和归档记录，下载器内的种子与文件不会删除。", -1)
              ]))]),
              _: 1
            }),
            _createVNode(_component_VCardActions, null, {
              default: _withCtx(() => [
                _createVNode(_component_VSpacer),
                _createVNode(_component_VBtn, {
                  variant: "text",
                  onClick: _cache[27] || (_cache[27] = $event => (clearDialog.value = false))
                }, {
                  default: _withCtx(() => [...(_cache[110] || (_cache[110] = [
                    _createTextVNode("取消", -1)
                  ]))]),
                  _: 1
                }),
                _createVNode(_component_VBtn, {
                  color: "warning",
                  variant: "flat",
                  loading: saving.value,
                  onClick: confirmClearTask
                }, {
                  default: _withCtx(() => [...(_cache[111] || (_cache[111] = [
                    _createTextVNode("清除", -1)
                  ]))]),
                  _: 1
                }, 8, ["loading"])
              ]),
              _: 1
            })
          ]),
          _: 1
        })
      ]),
      _: 1
    }, 8, ["modelValue"])
  ], 2))
}
}

};
const BrushFlowWorkbench = /*#__PURE__*/_export_sfc(_sfc_main, [['__scopeId',"data-v-4f602a2e"]]);

export { BrushFlowWorkbench as B };
