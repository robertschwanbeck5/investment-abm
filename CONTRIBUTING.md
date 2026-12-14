# Contributing to this repository

This file sets out the conventions for contributing to the repository. It
describes where each kind of file and note goes, and how to keep the
documentation and tests in step with the code and data. [README.md](README.md)
contains more information about the structure of the repository for users and
reviewers.

## Organization

| Path | Contents |
| ---- | ----- |
| `source/` | The source code for the project. The code is organized into one folder for each major part of the project. The model itself is in `source/model/`. Model calibration and validation are performed by the code in `source/calibration/` and `source/validation/`. Experiments are run with the code in `source/experiments/`. The dashboard does not belong to one part of the project, so its file, `app.py`, sits directly in `source/`. |
| `data/` | The data that support the project. Raw copies of externally sourced data files are in `data/raw/`. Any structured inputs produced from these files are saved in `data/input/`. Any structured outputs produced by the model are saved in `data/output/`. |
| `docs/` | One page for each file in `source/` and `data/`, at the same path, with `.md` in place of the file's extension. The folder holds nothing else. |
| `tests/` | One test file for each file in `source/` and `data/`, at the same path, named `test_<file>.py`. The folder also holds `conftest.py`, which holds the setup that all of the tests share. |
| `results/` | The results of experiments and analysis, synthesized from the source code and output data. Git does not track this folder. |
| `products/` | The final products of the work, such as the report, technical annex, and presentation. These documents are built from the docs, the code, the data, and the results. Therefore, the docs do not refer to them. |

## Style

### Code

The code follows the naming and layout rules of
[PEP 8](https://peps.python.org/pep-0008/), the standard style guide for Python
(van Rossum et al., 2001), together with the following conventions.

- **Imports:** `source/` is not an installed package. The repository has no
  packaging, such as a `pyproject.toml` file, a `setup.py` file, or an
  `__init__.py` file in `source/`. As a result, the code can be run without
  installing the model or reconfiguring the environment. Modules import each
  other by bare name, such as `from assets import Asset`. An import that is used
  only in type hints goes under `if TYPE_CHECKING:`, which avoids circular
  imports.
- **Names:** Modules, functions, and variables are named in `snake_case`,
  classes in `CapWords`, and module-level constants in `UPPER_CASE`. Names are
  full words rather than abbreviations, for example `revenue` rather than `rev`,
  except for symbols taken from the literature, such as `k`. Folder names are
  full words in lower case, for example `source` rather than `src`.
- **Docstrings:** Every module, class, and public function has a docstring. The
  docstring of a module says what the module does and references its page in
  `docs/`. Docstrings use the
  [Google style](https://google.github.io/styleguide/pyguide.html#38-comments-and-docstrings),
  with sections such as `Args:`, `Returns:`, `Raises:`, and `Attributes:`.
  [Documentation](#documentation) outlines what a docstring contains.
- **Type hints:** Every function and method gives the types of its arguments and
  of its return value. Each module that uses type hints begins with
  `from __future__ import annotations`.
- **Comments:** Code has no comments. Anything worth a comment goes in the
  docstring of the module, class, or function that it concerns, or on the file's
  page in `docs/`.
- **Values:** A value, such as a constant or a default, is defined once, in the
  file that it belongs to. Other files import the value rather than redefine it.
- **Errors:** A function checks any argument that would otherwise give an
  incorrect result without warning. When such an argument is invalid, the
  function raises an error, usually a `ValueError`, whose message says which
  values are allowed. Code does not correct invalid values without explicitly
  saying so.
- **Randomness:** Every random draw uses the model's random number generator,
  such as `self.rng` in an agent. Code does not use Python's `random` module or
  NumPy's global generator. As a result, a run can be reproduced exactly from
  its seed.
- **Scripts:** A file that is run as a script does its work in a function,
  usually `main`, which is called under `if __name__ == "__main__":`. As a
  result, tests can import the file without running it. A script builds its
  paths from `Path(__file__)`, so it works from any working directory.

### Writing

All writing in the repository, including README files, pages in `docs/`,
docstrings, and written research products, follows the style set out in the
seventh edition of the *Publication Manual of the American Psychological
Association* (American Psychological Association [APA], 2020). Additionally,
prioritize the following stylistic conventions.

- Write in full sentences, using formal academic language and tone, with
  standard English punctuation and grammar.
- Use clear, specific, and objective wording and discipline-appropriate
  terminology. Avoid jargon, colloquialisms, shorthand, slang, and contractions.
- Communicate one idea, or one sequence of ideas, in each sentence. When a
  sentence joins several separate ideas, split it into several sentences.
- Use paragraphs, sections, and files to organize related concepts logically and
  proximally to each other. Separate distinct concepts into distinct sections or
  files. When related concepts are in different sections or files, link them.
- Employ present and objective framing. Describe the code, the data, the model,
  and the literature in the present tense, as they are now.
- Refer to things and concepts directly. Do not omit the subject of a sentence
  or clause. Use a pronoun such as "it" only when the noun it stands for is
  clear.
- Balance technical accuracy and precision with conceptual straightforwardness
  and clarity. Avoid bias, vagueness, sensationalism, embellishment, and
  hyperbole.
- Explain details in full where they matter. A broad summary is appropriate
  where the details are not needed, but do not condense the text at the expense
  of coherence.
- Use one term for each concept, and use it everywhere. Where the code names the
  concept, use the same name, for example "revenue" rather than "sales" when the
  code says `revenue`.
- Define an abbreviation at its first use in each file, so that the file can be
  read on its own, for example "Elliott et al. (2014; EGJ)."
- Headings, table cells, and labels may use words or phrases rather than full
  sentences. A label names or defines a single value, such as an argument in a
  docstring, a constant, or a case in a test.
- Put the names of files, folders, functions, classes, variables, settings, and
  values from the code in backticks, for example `solve_values` and `k`.
- Wrap markdown text at a maximum of 80 characters per line. Do not break a link,
  a URL, or code in backticks across lines, even when the line exceeds 80
  characters as a result. Table rows, headings, and code blocks are exempt from
  this rule.

## Documentation

| Location | Audience | Contents |
| ----- | ----------- | ----- |
| `README.md` files | Someone finding their way around the repository. | What exists in each folder, and how to run it. |
| Docstrings in code | Someone reading the code. | What a module, class, or function does, its arguments, its outputs, and its units or restrictions when relevant, stated briefly. |
| `docs/` documentation | Someone who wants to understand the conceptual and design decisions. | How and why the code works as it does, with cited research sources. |

Reasoning and evidence go in `docs/`, not in docstrings. A docstring can point
to its page instead, for example with "docs/model/deals.md gives the evidence
behind each factor."

### Docs pages

Every page has the following sections, in this order.

```markdown
# <Concept>

Code: [`source/<path>/<file>.py`](<relative link>) | Data: [`data/<path>/<file>.<extension>`](<relative link>)

Tests: [`tests/<path>/test_<file>.py`](<relative link>)

## Scope and Purpose
Why the file exists and what role it plays within the project. This section
expresses high-level concepts and intentions rather than code or values. It
states which features of the project the file implements and what role it
plays in delivering those features. It is a paragraph or two, and it can be
read and understood without direct reference to the code.

## Implementation
How the file implements the intended features. The section opens with a short
overview of the file's structure, variables, classes, or functions.
Subsections then list definitions for these components, with one subsection for
each kind of definition, such as Imports, Constants, Variables, Dimensions,
Attributes, Properties, Methods, Functions, and Errors. Each item takes the form
"`name`: ...". The item says what the definition is or does, how it works, and
any details that matter for using or modifying it, in brief.

## Design Choices
Explanations for each major design choice. Each subsection corresponds to a key
design decision that was made, the reasoning or research that supports it, and
how it affects the functionality of the file.

## Assumptions and Limitations
Key assumptions and limitations of the file as it exists currently. This section
specifies the file's underlying assumptions, conceptual simplifications, limits
in its functionality or use cases, and known implementation issues. It is not
intended to be a list of feature requests or action items.

## Tests
Describes the tests in the corresponding test file. This section says what each
test class checks, how it performs those checks, and the framework in which
tests are run (for example, on cases worked out by hand, in the full model, or
in a limited version of the model).

## References
The full reference for each source that the page cites, in APA style, with its
DOI where it has one.
```

When writing documentation, adhere to the following conventions.

- The title names the feature of the project that the file implements, for
  example "Assets" for `assets.py`. The links under the title give the names of
  the file and its test file.
- A page gives measurement units only when the unit affects the functionality or
  use of the code, such as a time limit in seconds. When a page does not give
  units, any unit is valid.
- Write **Assumptions and Limitations** as documentation of known problems or
  caveats in the code at present, not a list of issues or to-dos. Handle the
  investigation and resolution of issues as described in
  [Issues and tasks](#issues-and-tasks).
- **A page describes its own file.** A page refers to another file only if its
  own file depends on that file. A file depends on another when it imports it,
  invokes it at runtime (for example, through `self.model.market`), or relies
  directly on its design. A page does not refer to the files that use its file,
  or to their constants, defaults, functions, or sections. A page may refer to
  guiding concepts, such as "firms hold shares," but not to the specifics of
  another file. This rule ensures that a page stays accurate until its own file,
  or a file that its file depends on, changes.
- A value in the code, such as a constant or a default, is documented on the
  page of the file that defines it. Pages for files that use the value link to
  that page rather than repeat the value. Other pages do not mention the value.
- Document a relationship between modules on the page of a file that uses them
  together, and only when the relationship affects the behavior of that file.
  For example, `assets.py` and `firms.py` interact with each other in
  `market.py`, so their relationship is described in `market.md`. This includes
  **Assumptions and Limitations** that stem from the way in which the files are
  used together.
- Where a page has nothing to say in a section, the section says "None."

## Tests

- Tests are written with Python's
  [`unittest`](https://docs.python.org/3/library/unittest.html). Each test class
  is a `unittest.TestCase`. No test uses [pytest](https://docs.pytest.org/)'s
  own features, such as fixtures, marks, or bare `assert` statements. Tests run
  with pytest from the repository root:

  ```bash
  python -m pytest tests
  ```

- When a test file cannot be loaded, pytest reports the file as an error and
  still runs the tests in the other files. By default, pytest would run no tests
  at all. `tests/conftest.py` changes this default, with the same effect as the
  option `--continue-on-collection-errors`.
- `python -m unittest discover` does not work in this repository, because only
  pytest runs `tests/conftest.py`, which sets the import path.
- The name of a test describes what the test checks. Where the name of the test
  does not explain the case in full, the test's docstring does, for example by
  saying why the expected value holds.
- For the tests, `tests/conftest.py` puts `source/` and each folder in `source/`
  on the import path. As a result, every module can be imported by its bare
  name, as described in [Code](#code). The files in `data/` are not modules, so
  the tests read them from their paths rather than import them.
- Where possible, a test of one file uses only the files that it needs. For
  example, most of the tests for `assets.py` and `firms.py` use a bare
  [Mesa](https://mesa.readthedocs.io/) model rather than an `Economy`. As a
  result, these tests still run when `economy.py` does not.

## Making changes

### Code

When changing code, work within the existing structure and context of the
codebase. Update only the files and functions that the change requires, plus any
files that depend directly on them. Keep modules independent of each other where
possible, and put classes and functions that can work independently in separate
modules. Prioritize extending existing functionality over reconfiguring it. If
the change must reorganize the code or modify existing behavior, record the
decision in [README.md](README.md) or in the **Design Choices** section of the
relevant page in `docs/`, depending on its scope.

### Data

Do not edit the data files in `data/` by hand. Instead, change the code that
produces them, and run it again, so that every file can be reproduced from the
raw data and the code. When you add or replace a raw data file in `data/raw/`,
record its source and the date on which it was retrieved in `docs/data/`.

### Docs and tests

When you add, rename, or remove a file in `source/` or `data/`, do the same to
its corresponding page in `docs/` and its test file in `tests/`, so that the
three folders maintain the same structure. A test file that has no tests yet
holds only a docstring saying that the file has no tests yet.

When you change a file, update its page and test file. Then check the pages of
the files that depend on it, as described in [Docs pages](#docs-pages). Run the
tests, as described in [Tests](#tests), before you share the change.

When you add, move, or remove a file, also update the map of the repository in
[README.md](README.md).

### Dependencies

`requirements.txt` pins the exact version of every package that the project
uses. The pinned versions install on Python 3.12 or later. Add a package only
when the code requires it. To add or update a package, install it in your
virtual environment, and check that the tests still pass. Then write the new
versions to `requirements.txt` with the following command.

```bash
python -m pip freeze > requirements.txt
```

### Issues and tasks

| Kind of item | Where it goes |
| ------------ | ------------- |
| Assumptions, conceptual limits, and known implementation issues. | The **Assumptions and Limitations** section of the file's page in `docs/`, written as documentation. |
| Work to be done, such as tasks, bugs to fix, requests, and ideas for changes. | [GitHub Issues](https://github.com/samantharosempanu/investment-abm/issues), which tracks issues for the whole repository. |

An item can exist in both places if it is both a limitation and something to
change. For example, a limitation that stems from a known bug can be documented
in `docs/` while a GitHub Issue tracks the work to fix the bug. When the fix is
merged, update the docs and close the issue.

Task lists do not go in `docs/`, and there are no to-do files for individual
folders. The code also contains no TODO comments.

Before you start a larger piece of work, open an issue for it, or comment on an
existing one, so that other contributors know what is in progress.

### Pull requests

Do work on a branch other than `main`, and merge it into `main` through a pull
request. The description of a pull request should state concretely and
succinctly what it changes. To close an issue when a pull request merges, write
"Fixes #12" in the pull request's description.

Keep each pull request to one topic, and bring the branch up to date with `main`
before you open the pull request.

Before you open a pull request, check the following.

- The tests run. Any test that fails is explained in the **Tests** section of
  its corresponding `docs/` page.
- Each changed file in `source/` has an up-to-date page in `docs/` and test file
  in `tests/`.
- [README.md](README.md) and other `README.md` files account for any changes
  made.
- `requirements.txt` lists any package that was added or updated.
- The pull request contains no sensitive data, results, credentials, or other
  files that Git should not track.

### AI agents

Contributors may use AI agents to write code, documentation, and tests. An AI
agent follows the same conventions as any other contributor.
[CLAUDE.md](CLAUDE.md) imports this file for Claude Code. Instruction files for
other AI agents should also point to this file rather than repeat its rules.

The following guidelines apply to all work that an AI agent produces.

- **Disclosure:** The description of a pull request must say when an agent wrote
  any of the changes directly.
- **Responsibility:** A contributor who uses an agent is responsible for
  everything that the agent produces, just as if the contributor had written it.
  The contributor must review all output and understand each change well enough
  to justify it before pushing it.
- **Decisions:** Choices about the model, its assumptions, its calibration, and
  the design of experiments must be made with a human in the loop. An agent may
  propose such a choice based on objective consideration, logical reasoning, and
  research sources, but a researcher must actively review it and make the
  decision. A major design choice should be justified on the appropriate page in
  `docs/`, under **Design Choices**.
- **Sources:** Every reference that an agent adds must be checked against the
  source material. The contributor must confirm that the source exists and that
  it supports the claims that cite it.
- **Data:** An agent must not invent data, parameter values, or results. Every
  value in the model must trace back to the data in `data/`, to the code in
  `source/` that produced it, to a cited reference source, or to a choice that
  the docs state as an assumption. Rather than edit data directly, an agent
  should write and document code that does so.
- **Tests:** An agent may not weaken or remove a test, or change an expected
  value, in order to make a failing test pass. A change to an expected value
  should be made only when the contributor agrees that the old value was wrong,
  and the test's docstring says why the new value holds.
- **Scope:** Tasks should be narrowly scoped to produce specific changes in a
  small number of related files. An agent should change only what the task
  requires. A change outside the task, such as a refactor, a rename, or an
  update to a dependency, should be proposed and decided separately, rather than
  made along with the task.
- **Confidentiality:** Unpublished data, results, drafts, credentials, and
  personal information must not be shared with an agent or an external service
  unless the contributor is permitted to share them.

Contributors are otherwise expected to follow applicable laws and policies on
the use of AI.

## References

American Psychological Association. (2020). *Publication manual of the American
Psychological Association* (7th ed.).
[https://doi.org/10.1037/0000165-000](https://doi.org/10.1037/0000165-000)

van Rossum, G., Warsaw, B., & Coghlan, A. (2001). *Style guide for Python code*
(PEP 8). Python Software Foundation.
[https://peps.python.org/pep-0008/](https://peps.python.org/pep-0008/)
