"""仅使用 H&R 助手公开的保护标签，保留历史默认标签。"""


def protection_tags():
    from app.sdk.plugin import PluginManager

    labels = PluginManager().run_plugin_method('HitAndRun', 'protection_tags')
    defaults = {'H&R', 'H&R待核验'}
    if labels is None:
        return defaults
    if not isinstance(labels, list) or not all(isinstance(tag, str) and tag for tag in labels):
        raise ValueError('助手保护标签不可用')
    return defaults.union(labels)
