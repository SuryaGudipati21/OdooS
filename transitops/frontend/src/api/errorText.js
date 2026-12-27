/**
 * What went wrong, as text.
 * The server explains a broken rule as text, but wrong input as a list of objects. The pages show the
 * answer as it is, and React cannot show objects: one mistyped number made the whole site go blank.
 */
export const errorText = (detail) => {
    if (!Array.isArray(detail)) return detail;

    return detail
        .map(({ loc, msg }) => {
            const field = String(loc[loc.length - 1]).replace(/_/g, " ");
            return `${field[0].toUpperCase()}${field.slice(1)}: ${msg}`;
        })
        .join(". ");
};
