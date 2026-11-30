export function candidateSchool(candidate: { school: string; department: string }) {
  const school = candidate.school.normalize('NFKC').replace(/\s+/g, '');
  const department = candidate.department.normalize('NFKC').replace(/\s+/g, '');
  return department && school.length > department.length && school.endsWith(department)
    ? school.slice(0, -department.length) : school;
}
