# Obsidian Skill Examples

Real-world usage examples demonstrating common interactions with Obsidian vaults.

## Example 1: Reading Context from Vault

**User request:** "What did I write about authentication in my notes?"

```bash
# First, search for notes containing "authentication"
VAULT=$(obsidian-cli print-default --path-only)
grep -r -l -i "authentication" "$VAULT" --include="*.md"
```

Output:
```
/Users/me/vault/Security/auth-patterns.md
/Users/me/vault/Projects/login-system.md
```

```bash
# Read the relevant notes
obsidian-cli print "Security/auth-patterns"
obsidian-cli print "Projects/login-system"
```

---

## Example 2: Saving Meeting Notes

**User request:** "Save these meeting notes to my vault"

```bash
VAULT=$(obsidian-cli print-default --path-only)
mkdir -p "$VAULT/Meetings"

cat > "$VAULT/Meetings/2024-01-15-standup.md" << 'EOF'
---
date: 2024-01-15
type: meeting
attendees: [Alice, Bob, Carol]
---

# Standup Meeting - January 15, 2024

## Attendees
- Alice
- Bob
- Carol

## Discussion
- Sprint progress review: on track for Friday release
- Blocker identified: API rate limiting affecting integration tests

## Action Items
- [ ] Alice: Investigate caching solutions for API calls
- [ ] Bob: Update deployment documentation
- [ ] Carol: Schedule follow-up with DevOps team

## Next Meeting
Friday, January 19 at 10am
EOF

echo "Created: Meetings/2024-01-15-standup.md"
```

---

## Example 3: Searching and Summarizing Notes

**User request:** "Find all my notes about React hooks"

```bash
VAULT=$(obsidian-cli print-default --path-only)

# Search for content matches with context
grep -r -n -i "react.*hook\|useStat\|useEffect" "$VAULT" --include="*.md"
```

Output:
```
/Users/me/vault/Dev/react-notes.md:15:The useEffect hook handles side effects
/Users/me/vault/Dev/react-notes.md:23:useState for local component state
/Users/me/vault/Projects/dashboard.md:42:Custom hooks: useAuth, useFetch
```

```bash
# Read the main notes for full context
obsidian-cli print "Dev/react-notes"
obsidian-cli print "Projects/dashboard"
```

---

## Example 4: Creating a Research Note

**User request:** "Create a note summarizing what we discussed about database optimization"

```bash
VAULT=$(obsidian-cli print-default --path-only)
mkdir -p "$VAULT/Research"

cat > "$VAULT/Research/database-optimization.md" << 'EOF'
---
created: 2024-01-15
tags: [database, performance, optimization]
status: draft
---

# Database Optimization Research

## Key Findings

### Indexing Strategies
- B-tree indexes for range queries
- Hash indexes for exact matches
- Composite indexes for multi-column queries

### Query Optimization
- EXPLAIN ANALYZE for query planning
- Avoid SELECT * in production
- Use connection pooling

### Caching Layers
- Redis for session data
- Application-level query caching
- Materialized views for complex aggregations

## Next Steps
- [ ] Benchmark current query performance
- [ ] Identify top 10 slowest queries
- [ ] Implement indexing recommendations

## References
- PostgreSQL documentation
- "High Performance MySQL" book notes
EOF

echo "Created: Research/database-optimization.md"
```

---

## Example 5: Appending to an Existing Note

**User request:** "Add this information to my project notes"

```bash
VAULT=$(obsidian-cli print-default --path-only)

# Check if note exists first
if obsidian-cli print "Projects/current-project" >/dev/null 2>&1; then
    cat >> "$VAULT/Projects/current-project.md" << 'EOF'

## Update - January 15

### New Requirements
- Added authentication via OAuth 2.0
- Dashboard must support dark mode
- Export functionality for reports

### Technical Decisions
- Using NextAuth.js for authentication
- Tailwind CSS with dark mode classes
- React-PDF for export generation
EOF
    echo "Appended to: Projects/current-project.md"
else
    echo "Note does not exist. Create it first."
fi
```

---

## Example 6: Organizing Notes with Move

**User request:** "Move all my recipe notes into a Recipes folder"

```bash
VAULT=$(obsidian-cli print-default --path-only)

# Find recipe-related notes
find "$VAULT" -name "*.md" -type f | sed "s|$VAULT/||" | grep -i "recipe\|cooking"
```

Output:
```
pasta-carbonara.md
chocolate-cake.md
chicken-tikka.md
```

```bash
# Move each to Recipes folder (updates all wikilinks automatically)
obsidian-cli move "pasta-carbonara" "Recipes/pasta-carbonara"
obsidian-cli move "chocolate-cake" "Recipes/chocolate-cake"
obsidian-cli move "chicken-tikka" "Recipes/chicken-tikka"
```

Output:
```
Moved note
from /Users/me/vault/pasta-carbonara.md
to /Users/me/vault/Recipes/pasta-carbonara.md
```

---

## Example 7: Creating a Daily Note

**User request:** "Create today's daily note"

```bash
VAULT=$(obsidian-cli print-default --path-only)
TODAY=$(date +%Y-%m-%d)
DAY_NAME=$(date +%A)

mkdir -p "$VAULT/Daily"

cat > "$VAULT/Daily/$TODAY.md" << EOF
---
date: $TODAY
type: daily
---

# $DAY_NAME, $TODAY

## Morning Review
- [ ] Check calendar
- [ ] Review yesterday's notes
- [ ] Set today's priorities

## Today's Focus


## Tasks
- [ ]

## Notes


## Evening Review
### What went well?

### What could improve?

### Tomorrow's priorities

EOF

echo "Created: Daily/$TODAY.md"
```

---

## Example 8: Finding Notes by Tag

**User request:** "Find all notes tagged with #project"

```bash
VAULT=$(obsidian-cli print-default --path-only)

# Search for tag in frontmatter or body
grep -r -l "tags:.*project\|#project" "$VAULT" --include="*.md"
```

Output:
```
/Users/me/vault/Projects/website-redesign.md
/Users/me/vault/Projects/api-migration.md
/Users/me/vault/Ideas/startup-concept.md
```

```bash
# Read summaries from each
for note in "Projects/website-redesign" "Projects/api-migration" "Ideas/startup-concept"; do
    echo "=== $note ==="
    obsidian-cli print "$note" | head -20
    echo ""
done
```

---

## Example 9: Bulk Note Listing

**User request:** "What notes do I have in my Projects folder?"

```bash
VAULT=$(obsidian-cli print-default --path-only)

# List all notes in Projects folder
find "$VAULT/Projects" -name "*.md" -type f | sed "s|$VAULT/||" | sort
```

Output:
```
Projects/api-migration.md
Projects/current-project.md
Projects/dashboard.md
Projects/login-system.md
Projects/website-redesign.md
```

---

## Example 10: Checking Note Existence Before Writing

**User request:** "Add to my reading list, or create it if it doesn't exist"

```bash
VAULT=$(obsidian-cli print-default --path-only)
NOTE_PATH="$VAULT/reading-list.md"

if [ -f "$NOTE_PATH" ]; then
    # Append new item
    cat >> "$NOTE_PATH" << 'EOF'
- [ ] "Designing Data-Intensive Applications" by Martin Kleppmann
EOF
    echo "Added to reading list"
else
    # Create new reading list
    cat > "$NOTE_PATH" << 'EOF'
# Reading List

## Currently Reading


## To Read
- [ ] "Designing Data-Intensive Applications" by Martin Kleppmann

## Completed

EOF
    echo "Created new reading list"
fi
```

---

## Example 11: Multi-Step Research Workflow

**User request:** "Research async patterns in JavaScript and save findings to my notes"

```bash
VAULT=$(obsidian-cli print-default --path-only)

# Step 1: Check for existing notes on the topic
echo "Searching for existing notes..."
EXISTING=$(grep -r -l -i "async\|await\|promise" "$VAULT" --include="*.md" 2>/dev/null | head -5)

if [ -n "$EXISTING" ]; then
    echo "Found related notes:"
    echo "$EXISTING" | sed "s|$VAULT/||"
fi

# Step 2: Create or update research note
mkdir -p "$VAULT/Dev/JavaScript"

cat > "$VAULT/Dev/JavaScript/async-patterns.md" << 'EOF'
---
created: 2024-01-15
tags: [javascript, async, patterns]
---

# JavaScript Async Patterns

## Callbacks
The original async pattern. Can lead to "callback hell."

```javascript
getData(function(result) {
    processData(result, function(processed) {
        saveData(processed, function(saved) {
            console.log('Done');
        });
    });
});
```

## Promises
Chainable, cleaner error handling.

```javascript
getData()
    .then(processData)
    .then(saveData)
    .then(() => console.log('Done'))
    .catch(handleError);
```

## Async/Await
Synchronous-looking async code.

```javascript
async function workflow() {
    try {
        const data = await getData();
        const processed = await processData(data);
        await saveData(processed);
        console.log('Done');
    } catch (error) {
        handleError(error);
    }
}
```

## Best Practices
- Use async/await for readability
- Always handle errors
- Consider Promise.all for parallel operations
- Use AbortController for cancellation

## Related Notes
- [[error-handling]]
- [[performance-optimization]]
EOF

echo "Created: Dev/JavaScript/async-patterns.md"
```

---

## Example 12: Cleaning Up Duplicate Notes

**User request:** "Find and remove any duplicate notes about the same meeting"

```bash
VAULT=$(obsidian-cli print-default --path-only)

# Find potential duplicates
find "$VAULT" -name "*standup*2024-01-15*.md" -type f | sed "s|$VAULT/||"
```

Output:
```
Meetings/standup-2024-01-15.md
standup-2024-01-15.md
```

```bash
# Compare contents
diff <(obsidian-cli print "Meetings/standup-2024-01-15") <(obsidian-cli print "standup-2024-01-15")

# If duplicate, delete the misplaced one
obsidian-cli delete "standup-2024-01-15"
```

Output:
```
Deleted note:  /Users/me/vault/standup-2024-01-15.md
```
