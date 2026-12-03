#!/bin/bash
#
# brew-audit-retry.sh <brew audit arguments...>
#
# `brew audit`, tried a second time after a pause. homebrew.yml audits every
# formula and cask through this.
#
# With --online the audit also asks the servers a formula or cask names
# (upstream's GitHub repository, the homepage), and those fail now and then for
# reasons of their own: on 2026-12-02 the cask audit failed in two runs out of
# two, once on GitHub's anonymous API limit (the workflow passes its token
# since) and once on a homepage that did not answer in time. An audit only
# reads, so running it again can do no harm. What fails twice stays red: a
# real finding is still there on the second try.
set -u
delay=${BREW_AUDIT_RETRY_DELAY:-60}
brew audit "$@" && exit 0
echo "::warning::brew audit $* failed, trying once more in ${delay}s"
sleep "$delay"
brew audit "$@" && exit 0
echo "::error::brew audit $* failed twice"
exit 1
