#!/usr/bin/env npx tsx
import { config, runTweetAction, validateContent } from '../lib/browser.js';

runTweetAction<{ tweetUrl: string; comment: string }>(
  async (page, { comment }) => {
    const tweet = page.locator('article[data-testid="tweet"]').first();
    const retweetButton = tweet.locator('[data-testid="retweet"]');
    await retweetButton.waitFor({ timeout: config.timeouts.elementWait });
    await retweetButton.click();
    await page.waitForTimeout(config.timeouts.afterClick);

    // Click quote option
    const quoteOption = page
      .getByRole('menuitem')
      .filter({ hasText: /Quote/i });
    await quoteOption.waitFor({ timeout: config.timeouts.elementWait });
    await quoteOption.click();
    await page.waitForTimeout(config.timeouts.afterClick * 1.5);

    // Find dialog with aria-modal="true"
    const dialog = page.locator('[role="dialog"][aria-modal="true"]');
    await dialog.waitFor({ timeout: config.timeouts.elementWait });

    // Fill comment
    const quoteInput = dialog.locator('[data-testid="tweetTextarea_0"]');
    await quoteInput.waitFor({ timeout: config.timeouts.elementWait });
    await quoteInput.click();
    await page.waitForTimeout(config.timeouts.afterClick / 2);
    await quoteInput.fill(comment);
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
      message: `Quote tweet posted: ${comment.slice(0, 50)}${comment.length > 50 ? '...' : ''}`,
    };
  },
  ({ comment }) => validateContent(comment, 'Comment'),
);
