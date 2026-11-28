import source from '../profile-intake/original/field-catalog.js?raw';

export type Discipline = { id: string; group: string; name: string };
/** The questionnaire's discipline catalog. Mentor matching requires a target from it (by id). */
export const disciplines: Discipline[] = (JSON.parse(source.slice(source.indexOf('['), source.lastIndexOf(']') + 1)) as Discipline[])
  .map(({ id, group, name }) => ({ id, group, name }));
export const disciplineGroups = [...new Set(disciplines.map(item => item.group))];
