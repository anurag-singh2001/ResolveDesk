"""Read-only counts for operators. No command-line switch enables PDF purging."""

import argparse
import sys

from app.core.db import get_engine, tenant_session
from app.core.tenancy import tenant_id_for
from app.core.tenant_config import load_tenant, tenant_dirs
from app.rag.pdf_retention import preview


def main() -> int:
    argparse.ArgumentParser(description=__doc__).parse_args()
    engine = get_engine()
    failed = False
    for folder in tenant_dirs():
        slug = load_tenant(folder).slug
        tid = tenant_id_for(slug)
        try:
            with tenant_session(tid, engine) as db:
                report = preview(db, tid)
            print(
                f"{slug}: preview only, days={report.days} due={report.due} "
                f"overdue={report.overdue} held={report.held} review={report.needs_review}"
            )
            failed |= bool(report.overdue or report.needs_review)
        except Exception as exc:
            print(f"{slug}: preview failed ({type(exc).__name__})", file=sys.stderr)
            failed = True
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
