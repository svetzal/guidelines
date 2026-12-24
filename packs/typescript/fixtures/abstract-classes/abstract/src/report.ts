export abstract class Report {
  abstract lines(): string[];

  print(): string {
    return this.lines().join("\n");
  }
}
