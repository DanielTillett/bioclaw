#!/usr/bin/env npx tsx
import { config, runTweetAction } from '../lib/browser.js';

runTweetAction(async (page) => {
  const tweet = page.locator('article[data-testid="tweet"]').first();
  const unlikeButton = tweet.locator('[data-testid="unlike"]');
  const likeButton = tweet.locator('[data-testid="like"]');

  // Check if already liked
  const alreadyLiked = await unlikeButton.isVisible().catch(() => false);
  if (alreadyLiked) {
    return { success: true, message: 'Tweet already liked' };
  }

  await likeButton.waitFor({ timeout: config.timeouts.elementWait });
  await likeButton.click();
  await page.waitForTimeout(config.timeouts.afterClick);

  // Verify
  const nowLiked = await unlikeButton.isVisible().catch(() => false);
  if (nowLiked) {
    return { success: true, message: 'Like successful' };
  }

  return {
    success: false,
    message: 'Like action completed but could not verify success',
  };
});
