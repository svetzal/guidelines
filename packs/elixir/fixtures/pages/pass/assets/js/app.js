import Sortable from "../vendor/sortable"

const Hooks = {
  Chart: {
    mounted() { this.el.innerHTML = draw(this.el.dataset.points) },
    updated() { this.el.innerHTML = draw(this.el.dataset.points) }
  },
  Map: {
    mounted() { this.el.append(newMap()) }
  },
  Clock: {
    mounted() { this.el.textContent = now() }
  }
}
