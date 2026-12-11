# Role permission matrix

Departments are the existing teams. The database table remains `teams`, and announcement audiences still use `Team` for a department. The screens say Department.

The API enforces these rules on every list, record, count, update, and file request. A valid login token is not enough: the employee must still be active in Neon.

CEO, Manager, and User remain the defaults. The CEO can allow or deny each action below for another employee, and can separately allow a manager to delegate that action. A CEO denial overrides the role default and any manager grant. A manager can grant an action only to an active member of their own department, and only when the CEO has allowed that manager both to perform the action and to delegate it. The recipient cannot pass it on. Salary administration, company-wide publishing, settings, and permission administration stay with the CEO. Every employee can still read their own salary and their own attendance.

| Action | CEO | Manager | User |
| --- | --- | --- | --- |
| Create teams and employees | Yes | No | No |
| View people | Company | Own team | Self |
| Change role, team, or active status | Other people only | No | No |
| Edit own phone and photo | Yes | Yes | Yes |
| Check in and check out | Self | Self | Self |
| View attendance | Company | Own team | Self |
| Correct attendance | Company, not self | Own team, not self | No |
| Request leave | Yes | Yes | Yes |
| Review leave | Company, not self | Own team, not self | No |
| Candidates and CVs | Company | Own hiring team | No |
| Create tasks | Company | Own team | No |
| Update task status | Company | Own team | Own tasks |
| Rate performance | Company, not self | Own team, not self | No |
| Read performance | Company | Own team | Self |
| Create or edit salary | Yes | No | No |
| Read salary | Company | Self only | Self only |
| Publish company announcements | Yes | No | No |
| Publish team announcements | Any team | Own team | No |
| Read announcements | All | Company and own team | Company and own team |
| Change attendance settings | Yes | No | No |

Salary figures are omitted from profile summaries, dashboards, and search results when the caller cannot view that salary. Deactivating an employee blocks the next request even if the token has not expired. Historical attendance, leave, tasks, and salary rows stay in the database.

The Manage access screen edits the actions below one at a time. A manager starts with the default. The CEO can turn each action on or off and, on a separate switch, allow that manager to delegate it. A denial overrides the role default and any manager grant on the next request. Viewing data and changing data are separate actions. A user does not receive these department actions unless a manager delegates one the CEO allowed them to delegate.

| Action | Manager default |
| --- | --- |
| View employee profiles | On |
| Invite a new employee | Off |
| Add an existing employee | Off |
| Edit employee name | Off |
| Edit contact details | Off |
| Remove from department | Off |
| View attendance | On |
| Correct attendance | On |
| View leave requests | On |
| Approve leave | On |
| View tasks | On |
| Assign tasks | On |
| View interviews | On |
| Change interviews | On |
| Download candidate CVs | On |
| View performance | On |
| Rate performance | On |
| Read department announcements | On |
| Publish to the department | On |

Remove from department keeps the account and its history. The person becomes a User with no department. Deactivating the company account stays a separate CEO action. Adding an existing employee looks up one active person by email and follows the transfer rules. It does not show the company directory. A manager must belong to a department. A user may have none. The CEO is not assigned to a department. The company must keep at least one active CEO.
