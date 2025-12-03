#!/usr/bin/env python3
"""
Script de test para visualizar datos de presión vs tiempo desde una base de datos.

Uso:
    python test_plot_sensor_data.py
"""

import sqlite3
import tkinter as tk
from tkinter import filedialog, messagebox
import matplotlib.pyplot as plt
from matplotlib.dates import DateFormatter
from datetime import datetime
import os
import sys

# Agregar el directorio raíz al path para importar módulos
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.persistence.database_schema import DatabaseSchema
from src.models.sensor_data_model import SensorData


def select_database_file():
    """Abre un diálogo para seleccionar un archivo de base de datos."""
    root = tk.Tk()
    root.withdraw()  # Ocultar la ventana principal
    
    file_path = filedialog.askopenfilename(
        title="Seleccionar base de datos",
        filetypes=[
            ("SQLite databases", "*.db"),
            ("All files", "*.*")
        ],
        initialdir=os.path.join(os.path.dirname(__file__), "..", "data")
    )
    
    root.destroy()
    return file_path if file_path else None


def get_test_ids_from_db(db_path: str) -> list:
    """Obtiene todos los test_ids únicos de la base de datos."""
    try:
        with sqlite3.connect(db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT DISTINCT test_id FROM sensor_data ORDER BY test_id")
            return [row[0] for row in cursor.fetchall()]
    except Exception as e:
        print(f"Error obteniendo test_ids: {e}")
        return []


def select_test_id(test_ids: list) -> str:
    """Permite al usuario seleccionar un test_id de una lista."""
    if not test_ids:
        messagebox.showerror("Error", "No se encontraron tests en la base de datos")
        return None
    
    if len(test_ids) == 1:
        return test_ids[0]
    
    root = tk.Tk()
    root.title("Seleccionar Test")
    root.geometry("400x300")
    
    selected_test_id = tk.StringVar(value=test_ids[0] if test_ids else "")
    
    tk.Label(root, text="Selecciona un test ID:", font=("Arial", 12)).pack(pady=10)
    
    listbox = tk.Listbox(root, height=10, font=("Arial", 10))
    listbox.pack(padx=20, pady=10, fill=tk.BOTH, expand=True)
    
    for test_id in test_ids:
        listbox.insert(tk.END, test_id)
    
    listbox.selection_set(0)
    listbox.see(0)
    
    def on_select():
        selection = listbox.curselection()
        if selection:
            selected_test_id.set(test_ids[selection[0]])
    
    def on_ok():
        root.quit()
    
    listbox.bind('<<ListboxSelect>>', lambda e: on_select())
    
    button_frame = tk.Frame(root)
    button_frame.pack(pady=10)
    
    tk.Button(button_frame, text="Seleccionar", command=on_ok, width=15).pack(side=tk.LEFT, padx=5)
    tk.Button(button_frame, text="Cancelar", command=lambda: root.quit(), width=15).pack(side=tk.LEFT, padx=5)
    
    root.mainloop()
    
    result = selected_test_id.get()
    root.destroy()
    
    return result if result else None


def plot_pressure_vs_time(db_path: str, test_id: str):
    """Genera un gráfico de presión vs tiempo para un test específico."""
    try:
        # Leer datos de la base de datos
        db = DatabaseSchema(db_path)
        sensor_data = db.get_sensor_data_range(test_id)
        
        if not sensor_data:
            messagebox.showerror("Error", f"No se encontraron datos para el test {test_id}")
            return
        
        print(f"✓ Cargados {len(sensor_data)} puntos de datos")
        
        # Parsear timestamps y extraer presiones
        timestamps = []
        pressures = []
        temperatures = []
        
        for data in sensor_data:
            try:
                # Intentar parsear el timestamp (puede ser ISO o HH:MM:SS)
                if 'T' in data.timestamp:
                    # Formato ISO completo
                    ts = datetime.fromisoformat(data.timestamp.replace('Z', '+00:00'))
                else:
                    # Formato HH:MM:SS - usar fecha de hoy como referencia
                    today = datetime.now().date()
                    time_parts = data.timestamp.split(':')
                    ts = datetime.combine(today, datetime.strptime(data.timestamp, '%H:%M:%S').time())
                
                timestamps.append(ts)
                pressures.append(data.pressure_bar)
                temperatures.append(data.temperature_c)
            except Exception as e:
                print(f"⚠️ Error parseando timestamp {data.timestamp}: {e}")
                continue
        
        if not timestamps:
            messagebox.showerror("Error", "No se pudieron parsear los timestamps")
            return
        
        # Calcular tiempo relativo desde el inicio (para mejor visualización)
        start_time = timestamps[0]
        relative_times = [(ts - start_time).total_seconds() for ts in timestamps]
        
        # Crear el gráfico
        fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12, 8))
        fig.suptitle(f'Test: {test_id}', fontsize=14, fontweight='bold')
        
        # Gráfico 1: Presión vs Tiempo Relativo
        ax1.plot(relative_times, pressures, 'b-', linewidth=1.5, label='Presión')
        ax1.set_xlabel('Tiempo desde inicio (segundos)', fontsize=11)
        ax1.set_ylabel('Presión (bar)', fontsize=11)
        ax1.set_title('Presión vs Tiempo Relativo', fontsize=12)
        ax1.grid(True, alpha=0.3)
        ax1.legend()
        
        # Estadísticas en el gráfico
        avg_pressure = sum(pressures) / len(pressures)
        max_pressure = max(pressures)
        min_pressure = min(pressures)
        ax1.axhline(y=avg_pressure, color='r', linestyle='--', alpha=0.5, label=f'Promedio: {avg_pressure:.2f} bar')
        ax1.axhline(y=max_pressure, color='g', linestyle='--', alpha=0.5, label=f'Máx: {max_pressure:.2f} bar')
        ax1.axhline(y=min_pressure, color='orange', linestyle='--', alpha=0.5, label=f'Mín: {min_pressure:.2f} bar')
        ax1.legend()
        
        # Gráfico 2: Presión vs Tiempo Absoluto
        ax2.plot(timestamps, pressures, 'b-', linewidth=1.5, label='Presión')
        ax2.set_xlabel('Tiempo', fontsize=11)
        ax2.set_ylabel('Presión (bar)', fontsize=11)
        ax2.set_title('Presión vs Tiempo Absoluto', fontsize=12)
        ax2.grid(True, alpha=0.3)
        ax2.legend()
        
        # Formatear el eje X con fechas
        date_format = DateFormatter('%H:%M:%S')
        ax2.xaxis.set_major_formatter(date_format)
        plt.setp(ax2.xaxis.get_majorticklabels(), rotation=45, ha='right')
        
        # Ajustar layout
        plt.tight_layout()
        
        # Mostrar estadísticas en consola
        print(f"\n📊 Estadísticas del test {test_id}:")
        print(f"   Total de puntos: {len(sensor_data)}")
        print(f"   Presión promedio: {avg_pressure:.2f} bar")
        print(f"   Presión máxima: {max_pressure:.2f} bar")
        print(f"   Presión mínima: {min_pressure:.2f} bar")
        print(f"   Rango: {max_pressure - min_pressure:.2f} bar")
        print(f"   Duración: {relative_times[-1]:.1f} segundos ({relative_times[-1]/60:.1f} minutos)")
        
        if temperatures:
            avg_temp = sum(temperatures) / len(temperatures)
            print(f"   Temperatura promedio: {avg_temp:.2f} °C")
        
        # Mostrar el gráfico
        plt.show()
        
    except Exception as e:
        messagebox.showerror("Error", f"Error generando gráfico:\n{str(e)}")
        import traceback
        traceback.print_exc()


def main():
    """Función principal del script."""
    print("=" * 60)
    print("Script de Visualización de Datos de Sensores")
    print("=" * 60)
    
    # Seleccionar archivo de base de datos
    print("\n1. Selecciona el archivo de base de datos (.db)")
    db_path = select_database_file()
    
    if not db_path:
        print("❌ No se seleccionó ningún archivo")
        return
    
    print(f"✓ Base de datos seleccionada: {os.path.basename(db_path)}")
    
    # Obtener lista de test_ids
    print("\n2. Obteniendo lista de tests...")
    test_ids = get_test_ids_from_db(db_path)
    
    if not test_ids:
        messagebox.showerror("Error", "No se encontraron tests en la base de datos")
        return
    
    print(f"✓ Se encontraron {len(test_ids)} test(s)")
    
    # Seleccionar test_id
    print("\n3. Selecciona el test a visualizar")
    test_id = select_test_id(test_ids)
    
    if not test_id:
        print("❌ No se seleccionó ningún test")
        return
    
    print(f"✓ Test seleccionado: {test_id}")
    
    # Generar gráfico
    print("\n4. Generando gráfico...")
    plot_pressure_vs_time(db_path, test_id)
    
    print("\n✅ Proceso completado")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n⚠️ Proceso cancelado por el usuario")
    except Exception as e:
        print(f"\n❌ Error inesperado: {e}")
        import traceback
        traceback.print_exc()
















