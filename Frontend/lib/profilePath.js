const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function isEmployeeId(value) {
  return UUID_RE.test(String(value || ""));
}

export function employeeLookupPath(value) {
  if (!value) return "";
  if (isEmployeeId(value)) return `/api/employees/${value}`;
  return `/api/employees/by-slug/${encodeURIComponent(value)}`;
}

export function profileHref(person, suffix = "") {
  const key = person?.slug || person?.id;
  return key ? `/users/${key}${suffix}` : "/users";
}
