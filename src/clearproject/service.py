"""One validated action boundary shared by the CLI and local HTTP service."""
from .workspace import Workspace

FIELDS = {
    'init': {}, 'link-codex': {'expected': str}, 'link-agent': {'expected': str, 'assistant': str}, 'configure': {'config': dict, 'expected': str},
    'review': {'expected': str, 'note': str, 'actor': str, 'allow_protected': bool, 'acknowledge': bool},
    'checkpoint': {'expected': str, 'note': str, 'actor': str},
    'task': {'expected': str, 'title': str, 'goal': str, 'criteria': list, 'actor': str, 'agreement': dict, 'confirmation': str},
    'update-task': {'expected': str, 'title': str, 'goal': str, 'criteria': list, 'actor': str},
    'begin': {'expected': str, 'actor': str},
    'progress': {'expected': str, 'phase': str, 'summary': str, 'checks': str, 'next_step': str, 'actor': str, 'agreement_checked': bool},
    'decision': {'expected': str, 'text': str, 'actor': str, 'supersedes': str, 'kind': str},
    'hold': {'expected': str, 'path': str, 'release': bool, 'actor': str},
    'edit': {'expected': str, 'path': str, 'source_hash': str, 'old': str, 'new': str},
    'issue': {'expected': str, 'text': str, 'issue_id': str, 'resolution': str},
    'propose': {'expected': str, 'path': str, 'content': str, 'reason': str, 'actor': str, 'base': str, 'based_on_current': bool, 'source_hash': (str, type(None))},
    'resolve': {'expected': str, 'proposal_id': str, 'choice': str, 'note': str, 'content': str, 'allow_protected': bool},
    'restore': {'expected': str, 'path': str, 'ref': str, 'reason': str},
    'verify': {'expected': str, 'allow_exec': bool},
    'deliver': {'expected': str, 'note': str, 'status': str, 'todos': list, 'completed_criteria': list,
                'manual_verification': str, 'acknowledge': bool},
}


def act(root, action, data, *, local=False):
    if action == 'edit' and not local:
        raise ValueError('直接编辑仅限本地命令行')
    if action not in FIELDS or not isinstance(data, dict):
        raise ValueError('无效操作或请求格式')
    fields = FIELDS[action]
    for key, value in data.items():
        allowed = fields.get(key)
        if type(value) not in (allowed if isinstance(allowed, tuple) else (allowed,)):
            raise ValueError('字段类型错误或字段未允许：' + key)
    if action != 'init' and action != 'configure' and not data.get('expected'):
        raise ValueError('缺少 expected 审阅令牌')
    method = {'init': 'initialize', 'link-codex': 'link_codex', 'link-agent': 'link_agent', 'update-task': 'update_task', 'restore': 'restore_proposal'}.get(action, action)
    if local and action == 'task':
        data = dict(data, require_agreement=True)
    if local and action == 'progress':
        data = dict(data, require_agreement_check=True)
    import inspect
    func = getattr(Workspace(root), method)
    try:
        inspect.signature(func).bind(**data)
    except TypeError as exc:
        raise ValueError('操作参数不完整：' + str(exc)) from exc
    return func(**data)
