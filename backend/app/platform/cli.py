"""Names the people who run the service.

    python -m app.platform.cli grant someone@example.com
    python -m app.platform.cli revoke someone@example.com
    python -m app.platform.cli list

There is deliberately no way to do this from the application: only someone who can run
commands on the server can make a platform admin.
"""

import sys

from sqlalchemy import Engine, select

from app.auth.models import User
from app.core.db import SessionFactory, get_engine


def main(arguments: list[str], engine: Engine | None = None) -> int:
    if not arguments or arguments[0] not in ("grant", "revoke", "list"):
        print(__doc__)
        return 2
    with SessionFactory(bind=engine or get_engine()) as session:
        if arguments[0] == "list":
            for email in session.scalars(
                select(User.email).where(User.is_platform_admin).order_by(User.email)
            ):
                print(email)
            return 0
        if len(arguments) != 2:
            print(__doc__)
            return 2
        user = session.scalar(select(User).where(User.email == arguments[1].lower()))
        if user is None:
            print(f"No account with the email {arguments[1]}. They sign up first.")
            return 1
        user.is_platform_admin = arguments[0] == "grant"
        session.commit()
        state = "now" if user.is_platform_admin else "no longer"
        print(f"{user.email} is {state} a platform admin.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
