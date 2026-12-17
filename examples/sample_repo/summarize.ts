// Made-up summarizer, used to demonstrate modelfit.
import Anthropic from "@anthropic-ai/sdk";

const client = new Anthropic();
const MODEL = process.env.SUMMARY_MODEL ?? "claude-opus-4-5";

export async function summarize(thread: string) {
  const res = await client.messages.create({
    model: MODEL,
    max_tokens: 2000,
    temperature: 0.2,
    messages: [{ role: "user", content: `Summarize: ${thread}` }],
  });
  return res.content.filter((b) => b.type === "text");
}
