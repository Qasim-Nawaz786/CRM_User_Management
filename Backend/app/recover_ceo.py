"""Print a single-use CEO reset link. The link is not written to the application log."""

import argparse

from app.accounts import issue_recovery_link
from app.db import tx


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a one-time CEO password reset link.")
    parser.add_argument("--email", required=True)
    args = parser.parse_args()
    with tx() as conn:
        link = issue_recovery_link(conn, args.email)
    print("Give this link only to the CEO. It expires in 1 hour and works once.")
    print(link)


if __name__ == "__main__":
    main()
