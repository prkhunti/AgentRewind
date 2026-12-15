# Release checklist

1. Verify the canonical remote and the package metadata's repository links.
2. Confirm control of the PyPI name before promising registry installation.
3. Run hosted CI, including both SDK lanes and clean-wheel smoke tests.
4. Update version/changelog together and mark the intended release as alpha.
5. Run the manual Release artifacts workflow; review the wheel/sdist contents.
6. Configure trusted publishing and a protected release environment before adding
   a publishing job. The current workflow builds artifacts only; it publishes nothing.
7. Publish only reviewed artifacts and create a matching tag/release with compatibility
   and cassette schema notes. Verify installation from the registry before changing
   the README quickstart to registry installation.

Do not include local cassettes or credentials in an artifact or release attachment.
