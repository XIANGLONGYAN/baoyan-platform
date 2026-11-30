export function safeReturnPath(value: string | null) {
  if (value && /^\/mentor-discovery(?:\?[^#]*)?$/.test(value)) return value.replace('/mentor-discovery', '/mentor-library');
  if (value && /^\/mentor-matching(?:\?[^#]*)?$/.test(value)) return value.replace('/mentor-matching', '/mentor-library/matching');
  if (!value || !/^\/(?:$|profile$|files(?:\/materials\/[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})?$|application-profile$|resume-review(?:\?[^#]*)?$|reading(?:\?[^#]*)?$|notices(?:\?[^#]*)?$|applications(?:\?[^#]*)?$|calendar(?:\?[^#]*)?$|interview(?:\/video)?(?:\?[^#]*)?$|mentor-matching$|mentor-library(?:\/matching|\/mentors\/[A-Za-z0-9_-]+)?(?:\?[^#]*)?$|mentor-intents(?:\?[^#]*)?$|mentor-outreach(?:\?[^#]*)?$|mentor-discovery(?:\?[^#]*)?$|materials(?:\/templates)?(?:\?[^#]*)?$|research(?:\/[A-Za-z0-9_-]+)?(?:\?[^#]*)?$)/.test(value)) return '/';
  return value;
}
