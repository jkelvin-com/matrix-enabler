/**
 * Opens the "N tasks running" line above the composer, and the Subagents and
 * Background groups, once each time they appear. A group folded by hand stays
 * folded until it leaves the screen (work ends, or the chat is left).
 *
 * The app has no setting for this, so it relies on the status stack's markup:
 * [data-slot="composer-status-stack"] and button.status-section-trigger.
 * If an update renames those, this plugin does nothing.
 *
 * Undo: switch it off in Capabilities > Plugins, or delete this folder.
 */

const STACK = '[data-slot="composer-status-stack"]'
const TRIGGER = 'button.status-section-trigger[aria-expanded]'

// The todo/plan, goal and queue headers share TRIGGER, so match ours by name.
const isOurs = trigger =>
  Boolean(
    trigger.closest('[data-slot="status-tasks-running"], [data-slot="composer-subagents"]') ||
      trigger.querySelector('.status-section-icon .codicon-server-process')
  )

export default {
  id: 'expand-running-tasks',
  name: 'Expand running tasks',
  description: 'Opens the running tasks line and the Subagents and Background groups by default.',
  register(ctx) {
    // One entry per mounted header. React makes a new button each time one appears.
    const seen = new WeakSet()

    const openOnce = trigger => {
      if (seen.has(trigger) || !trigger.closest(STACK) || !isOurs(trigger)) {
        return
      }

      seen.add(trigger)

      // click() moves neither focus nor the pointer.
      if (trigger.getAttribute('aria-expanded') === 'false') {
        trigger.click()
      }
    }

    const scan = root => {
      if (root.matches(TRIGGER)) {
        openOnce(root)
      }

      root.querySelectorAll(TRIGGER).forEach(openOnce)
    }

    // Composers mount anywhere (tiles, chat switches), so watch the body, but
    // only look inside nodes that were just added.
    const observer = new MutationObserver(records => {
      for (const record of records) {
        for (const node of record.addedNodes) {
          if (node instanceof Element && node.isConnected) {
            scan(node)
          }
        }
      }
    })

    observer.observe(document.body, { childList: true, subtree: true })
    ctx.onDispose(() => observer.disconnect())
    scan(document.body)
  }
}
