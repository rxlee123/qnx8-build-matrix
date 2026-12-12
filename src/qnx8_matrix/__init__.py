"""Static host-side QNX build evidence."""


def finding(rule, severity, target, file, line, message, fix):
    return dict(
        rule=rule,
        severity=severity,
        target=target,
        file=str(file),
        line=line,
        message=message,
        fix=fix,
    )
