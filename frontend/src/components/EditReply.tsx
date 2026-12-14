import { CircleCheck } from "lucide-react";

// The header edit_replies.py writes above the change lines, in either reply language
const CHANGED = /^(Changed:|Đã đổi:)\n/;
const TEXT = "whitespace-pre-wrap wrap-anywhere";

// An edit_plan reply with its list of changes in green under a tick
export function EditReply({ text }: { text: string }) {
  return text.split("\n\n").map((block, i) => {
    const header = CHANGED.exec(block);
    if (!header) {
      return (
        <p key={i} className={TEXT}>
          {block}
        </p>
      );
    }
    return (
      <div key={i} className="text-success">
        <p className="flex items-center gap-2 font-medium">
          <CircleCheck className="size-4 shrink-0" aria-hidden="true" />
          {header[1]}
        </p>
        <p className={TEXT}>{block.slice(header[0].length)}</p>
      </div>
    );
  });
}
