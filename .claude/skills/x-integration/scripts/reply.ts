#!/usr/bin/env npx tsx
import { config, runTweetAction, validateContent } from '../lib/browser.js';

runTweetAction<{ tweetUrl: string; content: string }>(
  async (page, { content }) => {
    const tweet = page.locator('article[data-testid="tweet"]').first();
    const replyButton = tweet.locator('[data-testid="reply"]');
    await replyButton.waitFor({ timeout: config.timeouts.elementWait });
    await replyButton.click();
    await page.waitForTimeout(config.timeouts.afterClick * 1.5);

    // Find dialog with aria-modal="true" to avoid matching other dialogs
    const dialog = page.locator('[role="dialog"][aria-modal="true"]');
    await dialog.waitFor({ timeout: config.timeouts.elementWait });

    // Fill reply content
    const replyInput = dialog.locator('[data-testid="tweetTextarea_0"]');
    await replyInput.waitFor({ timeout: config.timeouts.elementWait });
    await replyInput.click();
    await page.waitForTimeout(config.timeouts.afterClick / 2);
    await replyInput.fill(content);
    await page.waitForTimeout(config.timeouts.afterFill);

    // Click submit button
    const submitButton = dialog.locator('[data-testid="tweetButton"]');
    await submitButton.waitFor({ timeout: config.timeouts.elementWait });

    const isDisabled = await submitButton.getAttribute('aria-disabled');
    if (isDisabled === 'true') {
      return {
        success: false,
        message:
          'Submit button disabled. Content may be empty or exceed character limit.',
      };
    }

    await submitButton.click();
    await page.waitForTimeout(config.timeouts.afterSubmit);

    return {
      success: true,
      message: `Reply posted: ${content.slice(0, 50)}${content.length > 50 ? '...' : ''}`,
    };
  },
  ({ content }) => validateContent(content, 'Reply'),
);
