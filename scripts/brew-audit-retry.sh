#!/bin/bash
#
# brew-audit-retry.sh <brew audit arguments...>
#
# `brew audit`, tried up to three times with growing pauses. homebrew.yml audits
# every formula and cask through this.
#
# With --online the audit also asks the servers a formula or cask names
# (upstream's GitHub repository, the homepage), and those fail now and then for
# reasons of their own: on 2026-12-02 the cask audit failed in two runs out of
# two, once on GitHub's anonymous API limit (the workflow passes its token
# since) and once on a homepage that did not answer in time. An audit only
# reads, so running it again can do no harm.
#
# One more try a minute later was not enough on 2026-12-28 (run 52288332213,
# macos-15-intel): the runner could not resolve api.github.com, and a minute
# later the connection was reset. So the last try waits five minutes. What
# fails three times stays red: a real finding is still there on the third try.
set -u
tries=1
for delay in ${BREW_AUDIT_RETRY_DELAYS:-60 300}; do
    brew audit "$@" && exit 0
    echo "::warning::brew audit $* failed, trying again in ${delay}s"
    sleep "$delay"
    tries=$((tries + 1))
done
brew audit "$@" && exit 0
echo "::error::brew audit $* failed $tries times"
exit 1
